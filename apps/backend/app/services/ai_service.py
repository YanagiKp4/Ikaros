import base64
from pathlib import Path

import httpx

from apps.backend.app.core.config import (
    CLOUDFLARE_ACCOUNT_ID,
    CLOUDFLARE_AI_TOKEN,
)


MODEL = "@cf/google/gemma-4-26b-a4b-it"
SPEECH_MODEL = "@cf/openai/whisper-large-v3-turbo"
# Transcribir tarda cerca de un segundo por cada nueve de audio.
SPEECH_TIMEOUT_SECONDS = 240
DAILY_QUOTA_CODE = 3036
# Con estas frases de muestra, Whisper escribe bien el nombre de Ikaros y no confunde
# "pagar" con "parar".
SPOKEN_REQUEST_HINT = (
    "Ikaros, recuérdame pagar la luz. Avísame que apague el horno. "
    "¿Qué tengo pendiente? Anota esto."
)


class AiError(Exception):
    """El modelo no respondió o respondió algo que no se puede leer."""


class AiNotConfigured(AiError):
    pass


class AiQuotaExceeded(AiError):
    """Se agotó la cuota gratuita del día."""


class AiTimeout(AiError):
    pass


class AudioTooLong(AiError):
    """Transcribirlo tarda demasiado. Repetirlo gastaría la cuota otra vez."""


class WorkersAi:
    """Modelos de Cloudflare Workers AI.

    En el plan gratuito, pasar la cuota diaria da un error y no genera cobros.
    """

    def __init__(
        self,
        account_id: str | None = CLOUDFLARE_ACCOUNT_ID,
        token: str | None = CLOUDFLARE_AI_TOKEN,
        transport: httpx.BaseTransport | None = None,
    ):
        self.configured = bool(account_id and token)
        self._http = httpx.Client(
            base_url=(
                "https://api.cloudflare.com/client/v4/accounts/"
                f"{account_id}/ai/"
            ),
            headers={"Authorization": f"Bearer {token}"},
            timeout=60,
            transport=transport,
        )

    def chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        max_tokens: int = 1000,
        timeout: float = 45,
    ) -> dict:
        """Devuelve el mensaje del modelo: texto, herramientas o ambos."""
        payload = {
            "model": MODEL,
            "messages": messages,
            "temperature": 0.1,
            "max_completion_tokens": max_tokens,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        if tools:
            payload["tools"] = tools
        answer = self._post(
            "v1/chat/completions", json=payload, timeout=timeout
        )
        try:
            return answer["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as error:
            raise AiError("Respuesta ilegible de Workers AI") from error

    def transcribe(self, audio: Path, language: str | None = None) -> str:
        """El texto de un audio, o del sonido de un video. Vacío si nadie habla.

        El idioma solo se indica cuando el audio es un pedido de la persona.
        """
        payload = {
            "audio": base64.b64encode(audio.read_bytes()).decode(),
            # Sin esto, el modelo inventa frases en los silencios.
            "vad_filter": True,
        }
        if language:
            payload["language"] = language
            payload["initial_prompt"] = SPOKEN_REQUEST_HINT
        try:
            answer = self._post(
                f"run/{SPEECH_MODEL}", json=payload, timeout=SPEECH_TIMEOUT_SECONDS
            )
        except AiTimeout as error:
            raise AudioTooLong("El audio es demasiado largo") from error
        try:
            return answer["result"]["text"].strip()
        except (KeyError, TypeError, AttributeError) as error:
            raise AiError("Respuesta ilegible de Workers AI") from error

    def to_markdown(self, document: Path, name: str, mime_type: str) -> str | None:
        """El texto de un documento de oficina, o nada si está dañado.

        Convertir documentos no gasta la cuota.
        """
        with document.open("rb") as content:
            answer = self._post(
                "tomarkdown", files={"files": (name, content, mime_type)}
            )
        try:
            result = answer["result"][0]
            if result["format"] == "error":
                return None
            return result["data"].removeprefix(f"# {name}").strip()
        except (KeyError, IndexError, TypeError, AttributeError) as error:
            raise AiError("Respuesta ilegible de Workers AI") from error

    def _post(self, path: str, **request) -> dict:
        if not self.configured:
            raise AiNotConfigured

        try:
            response = self._http.post(path, **request)
        except httpx.ReadTimeout as error:
            raise AiTimeout("Workers AI tardó demasiado") from error
        except httpx.TransportError as error:
            raise AiError("Workers AI no respondió") from error

        if response.status_code != httpx.codes.OK:
            if _has_error_code(response, DAILY_QUOTA_CODE):
                raise AiQuotaExceeded
            raise AiError(f"Workers AI respondió HTTP {response.status_code}")

        try:
            return response.json()
        except ValueError as error:
            raise AiError("Respuesta ilegible de Workers AI") from error


def _has_error_code(response: httpx.Response, code: int) -> bool:
    # El formato del error cambia entre rutas; el código siempre va en el texto.
    return response.status_code == 429 and str(code) in response.text

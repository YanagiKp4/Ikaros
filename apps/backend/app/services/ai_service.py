import httpx

from apps.backend.app.core.config import (
    CLOUDFLARE_ACCOUNT_ID,
    CLOUDFLARE_AI_TOKEN,
)


MODEL = "@cf/google/gemma-4-26b-a4b-it"
DAILY_QUOTA_CODE = 3036


class AiError(Exception):
    """El modelo no respondió o respondió algo que no se puede leer."""


class AiNotConfigured(AiError):
    pass


class AiQuotaExceeded(AiError):
    """Se agotó la cuota gratuita del día."""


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
                f"{account_id}/ai/v1/"
            ),
            headers={"Authorization": f"Bearer {token}"},
            timeout=45,
            transport=transport,
        )

    def chat(
        self, messages: list[dict], tools: list[dict] | None = None
    ) -> dict:
        """Devuelve el mensaje del modelo: texto, herramientas o ambos."""
        if not self.configured:
            raise AiNotConfigured

        try:
            response = self._http.post("chat/completions", json={
                "model": MODEL,
                "messages": messages,
                **({"tools": tools} if tools else {}),
                "temperature": 0.1,
                "max_completion_tokens": 1000,
                "chat_template_kwargs": {"enable_thinking": False},
            })
        except httpx.TransportError as error:
            raise AiError("Workers AI no respondió") from error

        if response.status_code != httpx.codes.OK:
            if _has_error_code(response, DAILY_QUOTA_CODE):
                raise AiQuotaExceeded
            raise AiError(f"Workers AI respondió HTTP {response.status_code}")

        try:
            return response.json()["choices"][0]["message"]
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise AiError("Respuesta ilegible de Workers AI") from error


def _has_error_code(response: httpx.Response, code: int) -> bool:
    # El formato del error cambia entre rutas; el código siempre va en el texto.
    return response.status_code == 429 and str(code) in response.text

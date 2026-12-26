"""Lo que pasa cuando un archivo llega al asistente, por Telegram o por la web."""
import logging
from datetime import datetime, timezone
from pathlib import Path

from supabase import Client

from apps.backend.app.services.ai_service import (
    AiError,
    AiNotConfigured,
    AiQuotaExceeded,
    AudioTooLong,
)
from apps.backend.app.services.assistant_service import (
    FILE_MARK,
    MAX_MESSAGE_LENGTH,
    Assistant,
    AttachedFile,
    save_turn,
)
from apps.backend.app.services.file_reader import (
    Reading,
    UnreadableFile,
    UnsupportedFile,
)
from apps.backend.app.services.file_text_service import understand_file


logger = logging.getLogger(__name__)


def _read(
    client: Client, assistant: Assistant, file: dict, path: Path, is_voice: bool
) -> tuple[Reading | None, str]:
    """Lo que dice el archivo o, para la persona, por qué no se pudo leer."""
    try:
        reading = understand_file(
            client, assistant.ai, file, path, "es" if is_voice else None
        )
    except (AiNotConfigured, AiQuotaExceeded):
        raise
    except AudioTooLong:
        return None, "Es demasiado largo y no pude escucharlo."
    except AiError:
        logger.warning("Failed to read a received file", exc_info=True)
        return None, "No pude leerlo ahora. Lo intentaré otra vez en unos minutos."
    except UnsupportedFile:
        return None, "Es demasiado grande para leerlo o es de un tipo que no conozco."
    except UnreadableFile:
        return None, "No pude leerlo: puede estar dañado o tener contraseña."

    if reading is None:
        return None, (
            "No escuché ninguna voz." if is_voice
            else "No encontré nada que leer en él."
        )
    return reading, ""


def answer_file(
    client: Client,
    assistant: Assistant,
    user_id: str,
    file: dict,
    path: Path,
    text: str,
    time_zone: str,
    is_voice: bool = False,
) -> list[dict]:
    """Lee un archivo recién guardado y atiende el pedido que trae.

    Una nota de voz es el pedido mismo. Los demás archivos son información, y el
    pedido es el texto que los acompaña. Devuelve las dos filas de la conversación.
    """
    reading, problem = _read(client, assistant, file, path, is_voice)

    if is_voice and reading and len(reading.content) <= MAX_MESSAGE_LENGTH:
        request = f"{reading.content}\n{text}".strip()
        return assistant.reply(client, user_id, request, time_zone)

    if reading is None and not text:
        now = datetime.now(timezone.utc)
        return save_turn(
            client, user_id, f"{FILE_MARK} {file['name']}", problem, [], now
        )

    return assistant.reply(
        client, user_id, text, time_zone,
        AttachedFile(file["name"], reading, problem),
    )

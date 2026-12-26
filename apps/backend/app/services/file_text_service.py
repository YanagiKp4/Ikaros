"""Guarda lo que Ikaros entiende de cada archivo, una sola vez."""
import logging
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

from supabase import Client

from apps.backend.app.services.ai_service import (
    AiError,
    AiQuotaExceeded,
    AudioTooLong,
    WorkersAi,
)
from apps.backend.app.services.file_reader import (
    Reading,
    UnreadableFile,
    UnsupportedFile,
    check_readable,
    read_file,
)
from apps.backend.app.services.file_service import download_file


logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
# Más de lo que tarda la lectura más larga, para que nadie la repita a la vez.
RETRY_DELAY = timedelta(minutes=10)


def _quota_reset(now: datetime) -> datetime:
    """La cuota gratuita se renueva a las 00:00 UTC."""
    return datetime.combine(
        now.date() + timedelta(days=1), time(0, 5), timezone.utc
    )


def _update(client: Client, file_id: str, **values):
    values["updated_at"] = datetime.now(timezone.utc).isoformat()
    (
        client.table("file_texts")
        .update(values)
        .eq("file_id", file_id)
        .execute()
    )


def _reserve(client: Client, file_id: str) -> int | None:
    """Reserva el archivo y devuelve los intentos previos, o nada si no toca."""
    rows = (
        client.table("file_texts")
        .select("attempts")
        .eq("file_id", file_id)
        .eq("status", "pending")
        .execute()
        .data
    )
    if not rows:
        return None

    attempts = rows[0]["attempts"]
    now = datetime.now(timezone.utc)
    reserved = (
        client.table("file_texts")
        .update({
            "attempts": attempts + 1,
            "read_after": (now + RETRY_DELAY).isoformat(),
        })
        .eq("file_id", file_id)
        .eq("status", "pending")
        .eq("attempts", attempts)
        .execute()
        .data
    )
    return attempts if reserved else None


def understand_file(
    client: Client,
    ai: WorkersAi,
    file: dict,
    path: Path | None = None,
    language: str | None = None,
) -> Reading | None:
    """Lee un archivo pendiente y guarda el resultado.

    Sin path, descarga el contenido. Si el modelo falla, el archivo queda pendiente
    y read_next_file lo intenta de nuevo más tarde.
    """
    attempts = _reserve(client, file["id"])
    if attempts is None:
        return None
    # Se cuenta antes de leer: un archivo que tumbe el proceso no lo hará sin fin.
    if attempts >= MAX_ATTEMPTS:
        _update(client, file["id"], status="failed")
        return None

    try:
        check_readable(file)
        if path is not None:
            reading = read_file(ai, file, path, language)
        else:
            with NamedTemporaryFile(delete_on_close=False) as temporary:
                download_file(client, file, temporary)
                temporary.close()
                reading = read_file(ai, file, Path(temporary.name), language)
    except (UnsupportedFile, UnreadableFile, AudioTooLong) as error:
        _update(
            client, file["id"],
            status="unsupported" if isinstance(error, UnsupportedFile) else "failed",
        )
        raise
    except AiQuotaExceeded:
        _update(
            client, file["id"],
            attempts=attempts,
            read_after=_quota_reset(datetime.now(timezone.utc)).isoformat(),
        )
        raise

    if reading is None:
        _update(client, file["id"], status="empty")
    else:
        _update(
            client, file["id"],
            status="ready", summary=reading.summary, content=reading.content,
        )
    return reading


def read_next_file(client: Client, ai: WorkersAi):
    """Lee el archivo pendiente más antiguo, si hay alguno."""
    if not ai.configured:
        return

    pending = (
        client.table("file_texts")
        .select("file_id")
        .eq("status", "pending")
        .lte("read_after", datetime.now(timezone.utc).isoformat())
        .order("read_after")
        .limit(1)
        .execute()
        .data
    )
    if not pending:
        return

    files = (
        client.table("files")
        .select("*")
        .eq("id", pending[0]["file_id"])
        .execute()
        .data
    )
    # Pudo borrarse justo antes.
    if not files:
        return
    try:
        understand_file(client, ai, files[0])
    except (UnsupportedFile, UnreadableFile):
        pass
    except AiError as error:
        logger.warning("Failed to read a file: %s", type(error).__name__)

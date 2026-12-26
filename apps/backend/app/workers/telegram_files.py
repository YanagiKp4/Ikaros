import logging
import mimetypes
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TYPE_CHECKING

from fastapi import HTTPException, status
from supabase import Client

from apps.backend.app.services.file_service import ensure_space, store_file

if TYPE_CHECKING:
    from apps.backend.app.workers.telegram import TelegramBot


logger = logging.getLogger(__name__)

# Telegram no deja que un bot descargue archivos más grandes.
MAX_TELEGRAM_FILE_BYTES = 20 * 1024 * 1024

# Telegram solo da nombre a lo que se envía como archivo.
DEFAULT_NAMES = {
    "document": ("Archivo", None),
    "photo": ("Foto", "image/jpeg"),
    "voice": ("Nota de voz", "audio/ogg"),
    "audio": ("Audio", "audio/mpeg"),
    "video": ("Video", "video/mp4"),
    "video_note": ("Video", "video/mp4"),
}


@dataclass(frozen=True)
class Attachment:
    file_id: str
    name: str
    mime_type: str | None
    size: int


class AttachmentError(Exception):
    """Motivo, para la persona, por el que no se guardó el archivo."""


def find_attachment(message: dict) -> Attachment | None:
    for kind, (label, default_type) in DEFAULT_NAMES.items():
        content = message.get(kind)
        if not content:
            continue
        if kind == "photo":
            # Llega en varios tamaños, del menor al mayor.
            content = content[-1]

        mime_type = content.get("mime_type") or default_type
        # .oga es la extensión estándar de audio/ogg, pero pocos programas la abren.
        extension = (
            ".ogg" if mime_type == "audio/ogg"
            else mimetypes.guess_extension(mime_type or "") or ""
        )
        return Attachment(
            file_id=content["file_id"],
            name=content.get("file_name") or f"{label}{extension}",
            mime_type=mime_type,
            size=content.get("file_size") or 0,
        )

    return None


def save_attachment(
    client: Client,
    bot: "TelegramBot",
    message: dict,
    attachment: Attachment,
) -> dict | None:
    """Guarda el archivo. No devuelve nada si este mensaje ya se guardó."""
    chat_id = message["chat"]["id"]
    accounts = (
        client
        .table("telegram_accounts")
        .select("user_id")
        .eq("chat_id", chat_id)
        .execute()
        .data
    )
    if not accounts:
        raise AttachmentError(
            "Este chat no está vinculado a Ikaros. Vincúlalo desde "
            "Configuración y envía el archivo otra vez."
        )

    if attachment.size > MAX_TELEGRAM_FILE_BYTES:
        raise AttachmentError(
            "Telegram solo me deja recibir archivos de hasta 20 MB. "
            "Súbelo desde la web, que admite hasta 50 MB."
        )

    telegram_message = f"{chat_id}:{message['message_id']}"
    saved = (
        client
        .table("files")
        .select("id")
        .eq("telegram_message", telegram_message)
        .execute()
        .data
    )
    if saved:
        return None

    try:
        ensure_space(client, attachment.size)
        with NamedTemporaryFile(delete_on_close=False) as temporary:
            bot.download_file(attachment.file_id, temporary)
            temporary.close()
            return store_file(
                client,
                accounts[0]["user_id"],
                Path(temporary.name),
                attachment.name,
                attachment.mime_type,
                caption=message.get("caption"),
                telegram_message=telegram_message,
            )
    except HTTPException as error:
        if error.status_code == status.HTTP_409_CONFLICT:
            return None
        if error.status_code == status.HTTP_507_INSUFFICIENT_STORAGE:
            raise AttachmentError(
                "No queda espacio para este archivo. Borra alguno en la "
                "sección Archivos y envíalo otra vez."
            ) from error
        raise

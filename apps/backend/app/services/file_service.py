import logging
import re
from pathlib import Path
from typing import BinaryIO
from uuid import uuid4

import httpx
from fastapi import HTTPException, status
from postgrest import APIError
from storage3.exceptions import StorageApiError
from supabase import Client


logger = logging.getLogger(__name__)

BUCKET = "files"
# El plan gratuito de Supabase no admite archivos más grandes.
MAX_FILE_BYTES = 50_000_000
LINK_DURATION_SECONDS = 60 * 60
DEFAULT_MIME_TYPE = "application/octet-stream"

_STORAGE_ERRORS = (StorageApiError, httpx.HTTPError)


def _raise_database_error(error: APIError):
    if error.code == "42501":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para acceder a este archivo"
        ) from error

    if error.code == "23505":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ese archivo ya está guardado"
        ) from error

    if error.code in {"22P02", "22P05", "23514"}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Los datos del archivo no son válidos"
        ) from error

    raise HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail="Error al acceder al servicio de archivos"
    ) from error


def _raise_storage_error(error: Exception):
    raise HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail="Error al acceder al almacenamiento de archivos"
    ) from error


def _object_path(file: dict) -> str:
    return f"{file['user_id']}/{file['id']}"


def _clean_name(name: str) -> str:
    """Deja solo el nombre, sin carpetas ni caracteres de control."""
    name = re.split(r"[/\\]", name)[-1]
    name = "".join(char for char in name if char.isprintable()).strip()
    return name[:255] or "Archivo"


def _clean_mime_type(mime_type: str | None) -> str:
    mime_type = (mime_type or "").split(";")[0].strip().lower()
    if len(mime_type) > 255 or not re.fullmatch(
        r"[a-z0-9.+-]+/[a-z0-9.+-]+", mime_type
    ):
        return DEFAULT_MIME_TYPE
    return mime_type


def get_storage_usage(client: Client) -> dict:
    try:
        return client.rpc("storage_usage").execute().data[0]
    except APIError as error:
        _raise_database_error(error)


def ensure_space(client: Client, size: int):
    usage = get_storage_usage(client)
    if usage["used"] + size > usage["total"]:
        raise HTTPException(
            status_code=status.HTTP_507_INSUFFICIENT_STORAGE,
            detail="No queda espacio para este archivo"
        )


def get_files(client: Client, user_id: str):
    try:
        response = (
            client
            .table("files")
            .select("*, file_texts(status, summary)")
            .eq("user_id", user_id)
            .order("created_at", desc=True)
            .execute()
        )
    except APIError as error:
        _raise_database_error(error)

    return [_with_text(file) for file in response.data]


def _with_text(file: dict) -> dict:
    text = file.pop("file_texts", None) or {}
    return {
        **file,
        "text_status": text.get("status", "pending"),
        "summary": text.get("summary") or None,
    }


def get_file_text(client: Client, file_id: str, user_id: str) -> dict:
    """Lo que se leyó del archivo."""
    try:
        rows = (
            client
            .table("file_texts")
            .select("content")
            .eq("file_id", file_id)
            .eq("user_id", user_id)
            .execute()
            .data
        )
    except APIError as error:
        _raise_database_error(error)

    if not rows:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="File not found"
        )
    return rows[0]


def download_file(client: Client, file: dict, target: BinaryIO):
    target.write(client.storage.from_(BUCKET).download(_object_path(file)))


def _get_file(client: Client, file_id: str, user_id: str | None = None) -> dict:
    query = client.table("files").select("*").eq("id", file_id)
    if user_id is not None:
        query = query.eq("user_id", user_id)

    try:
        response = query.execute()
    except APIError as error:
        _raise_database_error(error)

    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="File not found"
        )

    return response.data[0]


def store_file(
    client: Client,
    user_id: str,
    content: Path,
    name: str,
    mime_type: str | None,
    *,
    caption: str | None = None,
    telegram_message: str | None = None,
) -> dict:
    size = content.stat().st_size
    ensure_space(client, size)

    file = {
        "id": str(uuid4()),
        "user_id": user_id,
        "name": _clean_name(name),
        "mime_type": _clean_mime_type(mime_type),
        "size": size,
        "caption": caption,
        "source": "telegram" if telegram_message else "web",
        "telegram_message": telegram_message,
    }
    path = _object_path(file)
    bucket = client.storage.from_(BUCKET)

    # Primero el contenido: así la lista nunca muestra un archivo a medias.
    try:
        bucket.upload(path, content, {"content-type": file["mime_type"]})
        response = client.table("files").insert(file).select("*").execute()
    except Exception as error:
        # Sin respuesta no se sabe si llegó a guardarse, y ocuparía espacio.
        try:
            bucket.remove([path])
        except _STORAGE_ERRORS:
            logger.warning("Failed to remove an incomplete file")

        if isinstance(error, APIError):
            _raise_database_error(error)
        if isinstance(error, _STORAGE_ERRORS):
            _raise_storage_error(error)
        raise

    return response.data[0]


def create_file_link(
    client: Client,
    file_id: str,
    user_id: str | None = None,
    download: bool = False,
) -> dict:
    """Enlace temporal al contenido. Sin user_id sirve cualquier archivo."""
    file = _get_file(client, file_id, user_id)
    options = {"download": file["name"]} if download else {}

    try:
        link = client.storage.from_(BUCKET).create_signed_url(
            _object_path(file), LINK_DURATION_SECONDS, options
        )
    except _STORAGE_ERRORS as error:
        _raise_storage_error(error)

    return {"url": link["signedURL"]}


def delete_file(client: Client, file_id: str, user_id: str):
    file = _get_file(client, file_id, user_id)

    # Si falla el segundo paso, borrar de nuevo termina el trabajo.
    try:
        client.storage.from_(BUCKET).remove([_object_path(file)])
    except _STORAGE_ERRORS as error:
        _raise_storage_error(error)

    try:
        (
            client
            .table("files")
            .delete()
            .eq("id", file_id)
            .eq("user_id", user_id)
            .execute()
        )
    except APIError as error:
        _raise_database_error(error)

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from postgrest import APIError
from supabase import Client

from apps.backend.app.core.config import TELEGRAM_BOT_USERNAME


LINK_CODE_DURATION = timedelta(minutes=15)


def hash_link_code(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def _raise_database_error(error: APIError):
    raise HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail="Error al acceder a la vinculación de Telegram"
    ) from error


def get_telegram_status(client: Client, user_id: str):
    try:
        response = (
            client
            .table("telegram_accounts")
            .select("linked_at")
            .eq("user_id", user_id)
            .execute()
        )
    except APIError as error:
        _raise_database_error(error)

    if not response.data:
        return {"linked": False}

    return {"linked": True, "linked_at": response.data[0]["linked_at"]}


def create_telegram_link(client: Client, user_id: str):
    if not TELEGRAM_BOT_USERNAME:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Telegram no está configurado en el servidor"
        )

    code = secrets.token_urlsafe(24)
    expires_at = datetime.now(timezone.utc) + LINK_CODE_DURATION

    try:
        (
            client
            .table("telegram_link_codes")
            .upsert({
                "user_id": user_id,
                "code_hash": hash_link_code(code),
                "expires_at": expires_at.isoformat(),
            })
            .execute()
        )
    except APIError as error:
        _raise_database_error(error)

    return {
        "url": f"https://t.me/{TELEGRAM_BOT_USERNAME}?start={code}",
        "expires_at": expires_at,
    }


def unlink_telegram(client: Client, user_id: str):
    try:
        (
            client
            .table("telegram_accounts")
            .delete()
            .eq("user_id", user_id)
            .execute()
        )
    except APIError as error:
        _raise_database_error(error)

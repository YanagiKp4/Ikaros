from fastapi import APIRouter, Depends, Response, status

from apps.backend.app.core.security import get_current_user
from apps.backend.app.schemas.telegram import (
    TelegramLinkResponse,
    TelegramStatusResponse,
)
from apps.backend.app.services.telegram_service import (
    create_telegram_link,
    get_telegram_status,
    unlink_telegram,
)


router = APIRouter(prefix="/telegram", tags=["Telegram"])


@router.get("", response_model=TelegramStatusResponse)
def read_telegram_status(current_user=Depends(get_current_user)):
    return get_telegram_status(current_user["client"], current_user["id"])


@router.post(
    "/link",
    response_model=TelegramLinkResponse,
    status_code=status.HTTP_201_CREATED
)
def add_telegram_link(current_user=Depends(get_current_user)):
    return create_telegram_link(current_user["client"], current_user["id"])


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def remove_telegram_link(current_user=Depends(get_current_user)):
    unlink_telegram(current_user["client"], current_user["id"])

    return Response(status_code=status.HTTP_204_NO_CONTENT)

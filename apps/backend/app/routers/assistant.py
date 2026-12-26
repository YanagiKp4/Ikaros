from collections.abc import Callable

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from postgrest import APIError

from apps.backend.app.core.security import get_current_user
from apps.backend.app.routers.files import received_file
from apps.backend.app.schemas.assistant import (
    AssistantMessageResponse,
    AssistantRequest,
    TimeZoneName,
)
from apps.backend.app.services.ai_service import (
    AiError,
    AiNotConfigured,
    AiQuotaExceeded,
)
from apps.backend.app.services.assistant_service import (
    Assistant,
    clear_messages,
    get_assistant,
    get_messages,
    to_response,
    undo_message,
)
from apps.backend.app.services.attachment_service import answer_file
from apps.backend.app.services.file_service import store_file


router = APIRouter(prefix="/assistant/messages", tags=["Assistant"])


def _database_error(error: APIError) -> HTTPException:
    if error.code == "22P02":
        return HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Los datos enviados no son válidos",
        )
    return HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail="Error al acceder a la conversación",
    )


@router.get("", response_model=list[AssistantMessageResponse])
def read_messages(current_user=Depends(get_current_user)):
    try:
        return get_messages(current_user["client"], current_user["id"])
    except APIError as error:
        raise _database_error(error) from error


def _reply(ask: Callable[[], list[dict]]) -> list[dict]:
    try:
        rows = ask()
    except AiNotConfigured as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="El asistente no está configurado en el servidor",
        ) from error
    except AiQuotaExceeded as error:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Se agotó el uso gratuito del asistente por hoy",
        ) from error
    except AiError as error:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="El asistente no respondió",
        ) from error
    except APIError as error:
        raise _database_error(error) from error
    return [to_response(row) for row in rows]


@router.post("", response_model=list[AssistantMessageResponse])
def send_message(
    request: AssistantRequest,
    current_user=Depends(get_current_user),
    assistant: Assistant = Depends(get_assistant),
):
    return _reply(lambda: assistant.reply(
        current_user["client"], current_user["id"], request.text, request.time_zone
    ))


@router.post("/file", response_model=list[AssistantMessageResponse])
async def send_file(
    request: Request,
    time_zone: TimeZoneName,
    name: str = Query(min_length=1, max_length=255),
    text: str = Query("", max_length=2000),
    current_user=Depends(get_current_user),
    assistant: Assistant = Depends(get_assistant),
):
    """Guarda el archivo del cuerpo y atiende el pedido que lo acompaña.

    Si el asistente falla, el archivo ya queda guardado.
    """
    client, user_id, caption = (
        current_user["client"], current_user["id"], text.strip()
    )
    async with received_file(request) as content:
        file = await run_in_threadpool(
            store_file, client, user_id, content, name,
            request.headers.get("content-type"), caption=caption or None,
        )
        return await run_in_threadpool(_reply, lambda: answer_file(
            client, assistant, user_id, file, content, caption, time_zone
        ))


@router.post("/{message_id}/undo", response_model=AssistantMessageResponse)
def undo(message_id: str, current_user=Depends(get_current_user)):
    try:
        return to_response(
            undo_message(current_user["client"], message_id, current_user["id"])
        )
    except APIError as error:
        raise _database_error(error) from error


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def remove_messages(current_user=Depends(get_current_user)):
    try:
        clear_messages(current_user["client"], current_user["id"])
    except APIError as error:
        raise _database_error(error) from error
    return Response(status_code=status.HTTP_204_NO_CONTENT)

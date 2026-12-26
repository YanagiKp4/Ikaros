import logging
import time
from functools import cache
from hmac import compare_digest
from threading import Lock
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, status

from apps.backend.app.schemas.file import FileLinkResponse
from apps.backend.app.services.assistant_service import get_assistant
from apps.backend.app.services.file_service import create_file_link
from apps.backend.app.services.file_text_service import read_next_file
from apps.backend.app.workers.reminder_worker import ReminderCycle


MIN_SECONDS_BETWEEN_CYCLES = 30

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/worker", tags=["Worker"])

_start_lock = Lock()
_cycle_lock = Lock()
_reading_lock = Lock()
_last_started_at = float("-inf")


@cache
def _get_cycle() -> ReminderCycle:
    return ReminderCycle()


def _run_cycle():
    # Un ciclo lento no debe solaparse con el siguiente.
    if not _cycle_lock.acquire(blocking=False):
        return
    try:
        _get_cycle().run()
    finally:
        _cycle_lock.release()


def _read_file():
    # Va aparte del ciclo: transcribir un audio largo no debe retrasar los avisos.
    if not _reading_lock.acquire(blocking=False):
        return
    try:
        read_next_file(_get_cycle().client, get_assistant().ai)
    except Exception:
        logger.exception("Failed to read a pending file")
    finally:
        _reading_lock.release()


@router.post("/run", status_code=status.HTTP_202_ACCEPTED)
def run_reminder_cycle(background_tasks: BackgroundTasks):
    """Lo llama Supabase Cron cada minuto.

    No pide credenciales porque solo procesa reminders ya vencidos; el intervalo
    minimo evita que llamadas repetidas generen carga.
    """
    global _last_started_at

    with _start_lock:
        now = time.monotonic()
        accepted = now - _last_started_at >= MIN_SECONDS_BETWEEN_CYCLES
        if accepted:
            _last_started_at = now

    if accepted:
        background_tasks.add_task(_run_cycle)
        background_tasks.add_task(_read_file)

    return {"accepted": accepted}


@router.post("/telegram", status_code=status.HTTP_204_NO_CONTENT)
def receive_telegram_update(
    update: dict,
    background_tasks: BackgroundTasks,
    secret: str = Header("", alias="X-Telegram-Bot-Api-Secret-Token"),
):
    """Lo llama Telegram con cada mensaje o botón pulsado."""
    inbox = _get_cycle().inbox
    if inbox is None or not compare_digest(
        secret.encode(), inbox.bot.webhook_secret.encode()
    ):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN)

    # Telegram repite el mensaje si la respuesta tarda, y el asistente puede
    # tardar: se confirma primero para no crear lo mismo dos veces.
    background_tasks.add_task(inbox.handle, update)


@router.post("/files/{file_id}/link", response_model=FileLinkResponse)
def create_backup_link(
    file_id: UUID,
    token: str = Header("", alias="X-Backup-Token"),
):
    """Lo llama el respaldo de GitHub para copiar cada archivo nuevo."""
    client = _get_cycle().client
    if not token or not client.rpc(
        "is_backup_token", {"candidate": token}
    ).execute().data:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN)

    return create_file_link(client, str(file_id))

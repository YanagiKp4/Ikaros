import time
from functools import cache
from threading import Lock

from fastapi import APIRouter, BackgroundTasks, status

from apps.backend.app.workers.reminder_worker import ReminderCycle


MIN_SECONDS_BETWEEN_CYCLES = 30

router = APIRouter(prefix="/worker", tags=["Worker"])

_start_lock = Lock()
_cycle_lock = Lock()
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

    return {"accepted": accepted}

import logging
import time
from datetime import datetime, timezone

from apps.backend.app.core.config import (
    REMINDER_WORKER_BATCH_SIZE,
    REMINDER_WORKER_INTERVAL_SECONDS,
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_WEBHOOK_URL,
)
from apps.backend.app.services.assistant_service import get_assistant
from apps.backend.app.services.file_text_service import read_next_file
from apps.backend.app.workers.reminder_processor import (
    ReminderProcessor,
    create_worker_client,
)
from apps.backend.app.workers.telegram import (
    ChannelDelivery,
    TelegramBot,
    TelegramInbox,
)


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s"
)
logger = logging.getLogger(__name__)


def _run_step(step, *args):
    """Un fallo pasajero, como un corte de red, no debe detener el worker."""
    try:
        step(*args)
    except Exception:
        logger.exception("Reminder worker step failed")


class ReminderCycle:
    """Una pasada completa: atiende Telegram y envía lo pendiente."""

    def __init__(self):
        self.client = client = create_worker_client()
        bot = TelegramBot(TELEGRAM_BOT_TOKEN) if TELEGRAM_BOT_TOKEN else None
        if bot is None:
            logger.warning("TELEGRAM_BOT_TOKEN is not set: Telegram is disabled")

        self.inbox = (
            TelegramInbox(client, bot, TELEGRAM_WEBHOOK_URL) if bot else None
        )
        self.processor = ReminderProcessor(
            client,
            REMINDER_WORKER_BATCH_SIZE,
            delivery=ChannelDelivery(client, bot),
        )

    def run(self):
        started_at = datetime.now(timezone.utc)
        logger.info("Reminder worker cycle started at=%s", started_at.isoformat())

        if self.inbox:
            _run_step(self.inbox.process_updates)
        _run_step(self.processor.recover_expired_leases, started_at)
        _run_step(self.processor.reconcile_delivery_outcomes)
        _run_step(self.processor.process_retries, started_at)
        _run_step(self.processor.cancel_completed_tasks, started_at)
        _run_step(self.processor.schedule_repeats, started_at)
        _run_step(self.processor.process_due_reminders, started_at)


def run_worker():
    if REMINDER_WORKER_INTERVAL_SECONDS <= 0:
        raise ValueError("Reminder worker interval must be positive")

    cycle = ReminderCycle()

    logger.info(
        "Reminder worker started interval_seconds=%s batch_size=%s",
        REMINDER_WORKER_INTERVAL_SECONDS,
        REMINDER_WORKER_BATCH_SIZE
    )

    try:
        while True:
            cycle.run()
            _run_step(read_next_file, cycle.client, get_assistant().ai)
            time.sleep(REMINDER_WORKER_INTERVAL_SECONDS)
    except KeyboardInterrupt:
        logger.info("Reminder worker shutting down")


if __name__ == "__main__":
    run_worker()

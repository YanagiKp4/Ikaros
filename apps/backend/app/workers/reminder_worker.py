import logging
import time
from datetime import datetime, timezone

from apps.backend.app.core.config import (
    REMINDER_WORKER_BATCH_SIZE,
    REMINDER_WORKER_INTERVAL_SECONDS,
    TELEGRAM_BOT_TOKEN,
)
from apps.backend.app.workers.reminder_processor import (
    ReminderProcessor,
    create_worker_client,
)
from apps.backend.app.workers.telegram import (
    ChannelDelivery,
    TelegramBot,
    TelegramLinker,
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


def run_worker():
    if REMINDER_WORKER_INTERVAL_SECONDS <= 0:
        raise ValueError("Reminder worker interval must be positive")

    client = create_worker_client()
    bot = TelegramBot(TELEGRAM_BOT_TOKEN) if TELEGRAM_BOT_TOKEN else None
    linker = TelegramLinker(client, bot) if bot else None
    if bot is None:
        logger.warning("TELEGRAM_BOT_TOKEN is not set: Telegram is disabled")

    processor = ReminderProcessor(
        client,
        REMINDER_WORKER_BATCH_SIZE,
        delivery=ChannelDelivery(client, bot),
    )

    logger.info(
        "Reminder worker started interval_seconds=%s batch_size=%s",
        REMINDER_WORKER_INTERVAL_SECONDS,
        REMINDER_WORKER_BATCH_SIZE
    )

    try:
        while True:
            cycle_started_at = datetime.now(timezone.utc)
            logger.info(
                "Reminder worker cycle started at=%s",
                cycle_started_at.isoformat()
            )

            if linker:
                _run_step(linker.process_updates)
            _run_step(processor.recover_expired_leases, cycle_started_at)
            _run_step(processor.reconcile_delivery_outcomes)
            _run_step(processor.process_retries, cycle_started_at)
            _run_step(processor.process_due_reminders, cycle_started_at)
            time.sleep(REMINDER_WORKER_INTERVAL_SECONDS)
    except KeyboardInterrupt:
        logger.info("Reminder worker shutting down")


if __name__ == "__main__":
    run_worker()

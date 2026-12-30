import math
import os
from pathlib import Path

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[4]
load_dotenv(PROJECT_ROOT / ".env")


def _require_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"{name} is required")
    return value


def _positive_float(name: str, default: str) -> float:
    raw_value = os.getenv(name, default)
    try:
        value = float(raw_value)
    except ValueError as error:
        raise RuntimeError(f"{name} must be a positive number") from error

    if not math.isfinite(value) or value <= 0:
        raise RuntimeError(f"{name} must be a positive number")

    return value


def _positive_int(name: str, default: str) -> int:
    raw_value = os.getenv(name, default)
    try:
        value = int(raw_value)
    except ValueError as error:
        raise RuntimeError(f"{name} must be a positive integer") from error

    if value <= 0:
        raise RuntimeError(f"{name} must be a positive integer")

    return value


def _nonnegative_int(name: str, default: str) -> int:
    raw_value = os.getenv(name, default)
    try:
        value = int(raw_value)
    except ValueError as error:
        raise RuntimeError(
            f"{name} must be a non-negative integer"
        ) from error

    if value < 0:
        raise RuntimeError(f"{name} must be a non-negative integer")

    return value


def _bounded_float(name: str, default: str, minimum: float, maximum: float):
    raw_value = os.getenv(name, default)
    try:
        value = float(raw_value)
    except ValueError as error:
        raise RuntimeError(f"{name} must be between 0 and 1") from error

    if not math.isfinite(value) or value < minimum or value > maximum:
        raise RuntimeError(f"{name} must be between 0 and 1")

    return value


def _validate_retry_delay_bounds(
    base_delay_seconds: int,
    max_delay_seconds: int,
):
    if max_delay_seconds < base_delay_seconds:
        raise RuntimeError(
            "REMINDER_RETRY_MAX_DELAY_SECONDS must be greater than or "
            "equal to REMINDER_RETRY_BASE_DELAY_SECONDS"
        )


SUPABASE_URL = _require_env("SUPABASE_URL")
SUPABASE_PUBLIC_KEY = _require_env("SUPABASE_PUBLIC_KEY")
SUPABASE_WORKER_KEY = os.getenv("SUPABASE_WORKER_KEY")

ALLOWED_ORIGINS = [
    origin.strip().rstrip("/")
    for origin in os.getenv("ALLOWED_ORIGINS", "http://localhost:5173").split(",")
    if origin.strip()
]

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_BOT_USERNAME = os.getenv("TELEGRAM_BOT_USERNAME", "").lstrip("@")
# Render define RENDER_EXTERNAL_URL. Sin una dirección pública, el worker
# consulta los mensajes en lugar de recibirlos.
_PUBLIC_URL = os.getenv("RENDER_EXTERNAL_URL", "").rstrip("/")
TELEGRAM_WEBHOOK_URL = f"{_PUBLIC_URL}/worker/telegram" if _PUBLIC_URL else None

# Sin estos dos valores, el asistente queda apagado y lo demás funciona igual.
CLOUDFLARE_ACCOUNT_ID = os.getenv("CLOUDFLARE_ACCOUNT_ID")
CLOUDFLARE_AI_TOKEN = os.getenv("CLOUDFLARE_AI_TOKEN")
# Telegram no dice la zona horaria de quien escribe; la web sí.
ASSISTANT_TIME_ZONE = os.getenv("ASSISTANT_TIME_ZONE", "America/Lima")

# Sin estos dos valores, no se puede conectar el calendario ni el correo. Al copiarlos
# se cuelan saltos de línea, que Google rechaza.
GOOGLE_CLIENT_ID = "".join(os.getenv("GOOGLE_CLIENT_ID", "").split())
GOOGLE_CLIENT_SECRET = "".join(os.getenv("GOOGLE_CLIENT_SECRET", "").split())

REMINDER_WORKER_INTERVAL_SECONDS = _positive_float(
    "REMINDER_WORKER_INTERVAL_SECONDS",
    "10"
)
REMINDER_WORKER_BATCH_SIZE = _positive_int(
    "REMINDER_WORKER_BATCH_SIZE",
    "10"
)
REMINDER_MAX_RETRIES = _nonnegative_int(
    "REMINDER_MAX_RETRIES",
    "3"
)
REMINDER_RETRY_BASE_DELAY_SECONDS = _positive_int(
    "REMINDER_RETRY_BASE_DELAY_SECONDS",
    "30"
)
REMINDER_RETRY_MAX_DELAY_SECONDS = _positive_int(
    "REMINDER_RETRY_MAX_DELAY_SECONDS",
    "300"
)
_validate_retry_delay_bounds(
    REMINDER_RETRY_BASE_DELAY_SECONDS,
    REMINDER_RETRY_MAX_DELAY_SECONDS,
)
REMINDER_RETRY_JITTER_RATIO = _bounded_float(
    "REMINDER_RETRY_JITTER_RATIO",
    "0.20",
    0,
    1,
)

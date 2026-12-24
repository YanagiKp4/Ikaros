import logging
from datetime import datetime, timezone

import httpx
from supabase import Client

from apps.backend.app.services.telegram_service import hash_link_code
from apps.backend.app.workers.reminder_processor import (
    DeliveryResult,
    PermanentDeliveryError,
    RetryableDeliveryError,
    SimulatedDelivery,
    UnknownDeliveryResultError,
)


logger = logging.getLogger(__name__)

# httpx registra cada URL en nivel INFO, y la URL de Telegram incluye el token.
logging.getLogger("httpx").setLevel(logging.WARNING)


class TelegramError(Exception):
    def __init__(self, status_code: int):
        super().__init__(f"Telegram respondió con HTTP {status_code}")
        self.status_code = status_code


class TelegramBot:
    def __init__(self, token: str, transport: httpx.BaseTransport | None = None):
        self._http = httpx.Client(
            base_url=f"https://api.telegram.org/bot{token}/",
            timeout=10,
            transport=transport,
        )

    def _call(self, method: str, payload: dict):
        response = self._http.post(method, json=payload)
        if response.status_code != httpx.codes.OK:
            raise TelegramError(response.status_code)
        return response.json()["result"]

    def send_message(self, chat_id: int, text: str):
        return self._call("sendMessage", {"chat_id": chat_id, "text": text})

    def get_updates(self, offset: int | None):
        payload = {"timeout": 0, "allowed_updates": ["message"]}
        if offset is not None:
            payload["offset"] = offset
        return self._call("getUpdates", payload)


class ChannelDelivery:
    """Envía cada recordatorio por el canal que eligió el usuario."""

    def __init__(self, client: Client, bot: TelegramBot | None):
        self.client = client
        self.bot = bot
        self._in_app = SimulatedDelivery()

    def deliver(self, reminder: dict, idempotency_key: str) -> DeliveryResult:
        if reminder["channel"] == "in_app":
            return self._in_app.deliver(reminder, idempotency_key)
        if reminder["channel"] == "telegram":
            return self._deliver_telegram(reminder)
        raise PermanentDeliveryError(error_code="channel_not_available")

    def _deliver_telegram(self, reminder: dict) -> DeliveryResult:
        if self.bot is None:
            raise RetryableDeliveryError(error_code="telegram_not_configured")

        try:
            title, chat_id = self._find_recipient(reminder["task_id"])
        except Exception as error:
            # Todavía no se envió nada, así que reintentar no duplica el aviso.
            raise RetryableDeliveryError(
                error_code="recipient_lookup_failed"
            ) from error

        if chat_id is None:
            raise PermanentDeliveryError(error_code="telegram_not_linked")

        try:
            self.bot.send_message(chat_id, f"⏰ Recordatorio: {title}")
        except TelegramError as error:
            code = f"telegram_{error.status_code}"
            # 400: chat inexistente. 403: el usuario bloqueó el bot.
            if error.status_code in (400, 403):
                raise PermanentDeliveryError(error_code=code) from error
            raise RetryableDeliveryError(error_code=code) from error
        except (httpx.ConnectError, httpx.ConnectTimeout) as error:
            raise RetryableDeliveryError(
                error_code="telegram_unreachable"
            ) from error
        except httpx.TransportError as error:
            raise UnknownDeliveryResultError(
                error_code="telegram_no_response"
            ) from error

        return DeliveryResult.confirmed_result()

    def _find_recipient(self, task_id: str) -> tuple[str, int | None]:
        task = (
            self.client
            .table("tasks")
            .select("title, user_id")
            .eq("id", task_id)
            .execute()
            .data[0]
        )
        accounts = (
            self.client
            .table("telegram_accounts")
            .select("chat_id")
            .eq("user_id", task["user_id"])
            .execute()
            .data
        )
        return task["title"], accounts[0]["chat_id"] if accounts else None


class TelegramLinker:
    """Vincula el chat de quien abre el enlace t.me/<bot>?start=<código>."""

    def __init__(self, client: Client, bot: TelegramBot):
        self.client = client
        self.bot = bot
        self._offset: int | None = None

    def process_updates(self):
        for update in self.bot.get_updates(self._offset):
            self._offset = update["update_id"] + 1
            message = update.get("message", {})
            text = message.get("text", "")
            if (
                message.get("chat", {}).get("type") != "private"
                or text.split(" ")[0] != "/start"
            ):
                continue

            chat_id = message["chat"]["id"]
            try:
                reply = self._link(chat_id, text.removeprefix("/start").strip())
            except Exception:
                logger.exception("Failed to link a Telegram account")
                reply = "No se pudo vincular la cuenta. Abre el enlace otra vez."

            try:
                self.bot.send_message(chat_id, reply)
            except (TelegramError, httpx.TransportError):
                logger.warning("Failed to reply to a Telegram /start message")

    def _link(self, chat_id: int, code: str) -> str:
        if not code:
            return "Para recibir recordatorios, abre el enlace que te da Ikaros."

        code_hash = hash_link_code(code)
        codes = (
            self.client
            .table("telegram_link_codes")
            .select("user_id")
            .eq("code_hash", code_hash)
            .gt("expires_at", datetime.now(timezone.utc).isoformat())
            .execute()
            .data
        )
        if not codes:
            return "Este enlace ya venció o ya se usó. Pide uno nuevo en Ikaros."

        # Un chat pertenece a una sola cuenta: la última que lo vinculó.
        (
            self.client
            .table("telegram_accounts")
            .delete()
            .eq("chat_id", chat_id)
            .execute()
        )
        (
            self.client
            .table("telegram_accounts")
            .upsert({
                "user_id": codes[0]["user_id"],
                "chat_id": chat_id,
                "linked_at": datetime.now(timezone.utc).isoformat(),
            })
            .execute()
        )
        (
            self.client
            .table("telegram_link_codes")
            .delete()
            .eq("code_hash", code_hash)
            .execute()
        )
        return "¡Listo! Aquí recibirás tus recordatorios de Ikaros."

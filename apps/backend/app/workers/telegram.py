import logging
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import BinaryIO

import httpx
from postgrest import APIError
from supabase import Client

from apps.backend.app.core.config import ASSISTANT_TIME_ZONE
from apps.backend.app.services.ai_service import (
    AiError,
    AiNotConfigured,
    AiQuotaExceeded,
)
from apps.backend.app.services.assistant_service import (
    Assistant,
    can_undo,
    get_assistant,
    undo_message,
)
from apps.backend.app.services.attachment_service import answer_file
from apps.backend.app.services.telegram_service import hash_link_code
from apps.backend.app.workers.reminder_processor import (
    DeliveryResult,
    PermanentDeliveryError,
    RetryableDeliveryError,
    SimulatedDelivery,
    UnknownDeliveryResultError,
)
from apps.backend.app.workers.telegram_files import (
    Attachment,
    AttachmentError,
    find_attachment,
    save_attachment,
)


logger = logging.getLogger(__name__)

# httpx registra cada URL en nivel INFO, y la URL de Telegram incluye el token.
logging.getLogger("httpx").setLevel(logging.WARNING)


MAX_REQUEST_LENGTH = 2000
# Lo que se repite de una nota de voz, para comprobar que se entendió.
MAX_QUOTE_LENGTH = 1000

UPDATE_TYPES = ["message", "callback_query"]

SNOOZE_OPTIONS = {
    "10m": ("10 min", timedelta(minutes=10)),
    "1h": ("1 hora", timedelta(hours=1)),
    "1d": ("1 día", timedelta(days=1)),
}


class TelegramError(Exception):
    def __init__(self, status_code: int):
        super().__init__(f"Telegram respondió con HTTP {status_code}")
        self.status_code = status_code


class TelegramBot:
    def __init__(self, token: str, transport: httpx.BaseTransport | None = None):
        # Se deriva del token para no pedir otra clave.
        self.webhook_secret = sha256(f"webhook:{token}".encode()).hexdigest()
        self._file_url = f"https://api.telegram.org/file/bot{token}/"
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

    def send_message(self, chat_id: int, text: str, buttons: list | None = None):
        payload = {"chat_id": chat_id, "text": text}
        if buttons:
            payload["reply_markup"] = {"inline_keyboard": buttons}
        return self._call("sendMessage", payload)

    def replace_message(self, chat_id: int, message_id: int, text: str):
        """Cambia el texto y quita los botones."""
        return self._call("editMessageText", {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": text,
        })

    def show_typing(self, chat_id: int):
        return self._call(
            "sendChatAction", {"chat_id": chat_id, "action": "typing"}
        )

    def answer_button(self, query_id: str, text: str):
        return self._call(
            "answerCallbackQuery", {"callback_query_id": query_id, "text": text}
        )

    def download_file(self, file_id: str, target: BinaryIO):
        path = self._call("getFile", {"file_id": file_id})["file_path"]
        with self._http.stream("GET", self._file_url + path) as response:
            if response.status_code != httpx.codes.OK:
                raise TelegramError(response.status_code)
            for chunk in response.iter_bytes():
                target.write(chunk)

    def set_webhook(self, url: str):
        return self._call("setWebhook", {
            "url": url,
            "secret_token": self.webhook_secret,
            "allowed_updates": UPDATE_TYPES,
        })

    def get_updates(self, offset: int | None):
        payload = {"timeout": 0, "allowed_updates": UPDATE_TYPES}
        if offset is not None:
            payload["offset"] = offset
        return self._call("getUpdates", payload)


def reminder_buttons(reminder_id: str) -> list:
    return [
        [{"text": "✅ Hecho", "callback_data": f"done:{reminder_id}"}],
        [
            {"text": f"💤 {label}", "callback_data": f"{key}:{reminder_id}"}
            for key, (label, _) in SNOOZE_OPTIONS.items()
        ],
    ]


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
            self.bot.send_message(
                chat_id,
                f"⏰ Recordatorio: {title}",
                reminder_buttons(reminder["id"]),
            )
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


class TelegramInbox:
    """Atiende lo que el usuario hace en el chat del bot.

    Vincula a quien abre el enlace t.me/<bot>?start=<código>, guarda los archivos
    que recibe y procesa los botones de cada recordatorio.
    """

    def __init__(
        self,
        client: Client,
        bot: TelegramBot,
        webhook_url: str | None = None,
        assistant: Assistant | None = None,
    ):
        self.client = client
        self.bot = bot
        self.webhook_url = webhook_url
        self.assistant = assistant or get_assistant()
        self._webhook_ready = False
        self._offset: int | None = None

    def process_updates(self):
        """Registra el webhook una vez o, si no hay, consulta los mensajes."""
        if self.webhook_url:
            if not self._webhook_ready:
                self.bot.set_webhook(self.webhook_url)
                self._webhook_ready = True
            return

        for update in self.bot.get_updates(self._offset):
            self._offset = update["update_id"] + 1
            self.handle(update)

    def handle(self, update: dict):
        if "callback_query" in update:
            self._handle_button(update["callback_query"])
        else:
            self._handle_message(update.get("message", {}))

    def _handle_message(self, message: dict):
        attachment = find_attachment(message)
        if attachment and message["chat"]["type"] == "private":
            self._handle_file(message, attachment)
            return

        text = message.get("text", "").strip()
        if message.get("chat", {}).get("type") != "private" or not text:
            return

        chat_id = message["chat"]["id"]
        if text.split(" ")[0] != "/start":
            self._send_answer(
                chat_id, *self._answer(lambda: self._ask_assistant(chat_id, text))
            )
            return

        try:
            reply = self._link(chat_id, text.removeprefix("/start").strip())
        except Exception:
            logger.exception("Failed to link a Telegram account")
            reply = "No se pudo vincular la cuenta. Abre el enlace otra vez."

        try:
            self.bot.send_message(chat_id, reply)
        except (TelegramError, httpx.TransportError):
            logger.warning("Failed to reply to a Telegram /start message")

    def _answer(
        self, ask: Callable[[], tuple[str, list | None]]
    ) -> tuple[str, list | None]:
        """La respuesta del asistente, o por qué no pudo responder."""
        try:
            return ask()
        except AiNotConfigured:
            reply = "El asistente todavía no está activado."
        except AiQuotaExceeded:
            reply = (
                "Se acabó el uso gratuito del asistente. Se recupera unas 24 horas "
                "después de gastarlo. Tus recordatorios siguen llegando."
            )
        except AiError:
            logger.warning("The assistant did not answer", exc_info=True)
            reply = "El asistente no respondió. Escríbeme otra vez en un momento."
        except Exception:
            logger.exception("Failed to process a Telegram request")
            reply = "Algo falló y no sé si se guardó. Revísalo en Ikaros."
        return reply, None

    def _send_answer(self, chat_id: int, reply: str, buttons: list | None):
        try:
            # Telegram admite hasta 4096 caracteres por mensaje.
            self.bot.send_message(chat_id, reply[:4096], buttons)
        except (TelegramError, httpx.TransportError):
            logger.warning("Failed to send an assistant reply")

    def _ask_assistant(self, chat_id: int, text: str) -> tuple[str, list | None]:
        user_id = self._find_user(chat_id)
        if user_id is None:
            return "Vincula este chat desde Configuración en Ikaros.", None
        if len(text) > MAX_REQUEST_LENGTH:
            return "Es demasiado largo. Mándamelo en partes.", None

        self._show_typing(chat_id)
        answer = self.assistant.reply(
            self.client, user_id, text, ASSISTANT_TIME_ZONE
        )[1]
        return answer["content"], self._undo_button(answer)

    def _show_typing(self, chat_id: int):
        try:
            self.bot.show_typing(chat_id)
        except (TelegramError, httpx.TransportError):
            logger.warning("Failed to show the typing status")

    @staticmethod
    def _undo_button(answer: dict) -> list | None:
        if not can_undo(answer):
            return None
        return [[{"text": "↩️ Deshacer", "callback_data": f"undo:{answer['id']}"}]]

    def _find_user(self, chat_id: int) -> str | None:
        accounts = (
            self.client
            .table("telegram_accounts")
            .select("user_id")
            .eq("chat_id", chat_id)
            .execute()
            .data
        )
        return accounts[0]["user_id"] if accounts else None

    def _handle_file(self, message: dict, attachment: Attachment):
        chat_id = message["chat"]["id"]
        self._show_typing(chat_id)
        # Una nota de voz reenviada es de otra persona: se guarda, no se obedece.
        is_voice = "voice" in message and "forward_origin" not in message
        buttons = None
        with TemporaryDirectory() as folder:
            path = Path(folder) / "file"
            try:
                file = save_attachment(
                    self.client, self.bot, message, attachment, path
                )
                if file is None:
                    return
            except AttachmentError as error:
                reply = str(error)
            except Exception:
                logger.exception("Failed to save a Telegram file")
                reply = "No se pudo guardar el archivo. Envíalo otra vez."
            else:
                reply, buttons = self._answer(
                    lambda: self._answer_file(
                        file, path, message.get("caption", "").strip(), is_voice
                    )
                )
                if not is_voice:
                    reply = f"📎 Guardado en Archivos: {file['name']}\n\n{reply}"

        self._send_answer(chat_id, reply, buttons)

    def _answer_file(
        self, file: dict, path: Path, caption: str, is_voice: bool
    ) -> tuple[str, list | None]:
        question, answer = answer_file(
            self.client, self.assistant, file["user_id"], file, path, caption,
            ASSISTANT_TIME_ZONE, is_voice,
        )
        reply = answer["content"]
        if is_voice:
            said = question["content"]
            if len(said) > MAX_QUOTE_LENGTH:
                said = f"{said[:MAX_QUOTE_LENGTH]}…"
            reply = f"🎙️ «{said}»\n\n{reply}"
        return reply, self._undo_button(answer)

    def _handle_button(self, query: dict):
        message = query.get("message")
        if not message:
            return

        chat_id = message["chat"]["id"]
        action, _, reminder_id = query.get("data", "").partition(":")
        new_text = None
        try:
            notice, new_text = self._apply_button(chat_id, action, reminder_id)
        except Exception:
            logger.exception("Failed to process a Telegram button")
            notice = "No se pudo guardar. Inténtalo otra vez."

        try:
            self.bot.answer_button(query["id"], notice)
        except (TelegramError, httpx.TransportError):
            logger.warning("Failed to answer a Telegram button")

        if new_text:
            try:
                self.bot.replace_message(
                    chat_id, message["message_id"], new_text
                )
            except (TelegramError, httpx.TransportError):
                logger.warning("Failed to update a Telegram reminder")

    def _apply_button(
        self, chat_id: int, action: str, reminder_id: str
    ) -> tuple[str, str | None]:
        """Devuelve el aviso breve y el texto que reemplaza al mensaje."""
        user_id = self._find_user(chat_id)
        if user_id is None:
            return "Este chat ya no está vinculado a Ikaros.", None

        if action == "undo":
            message = undo_message(self.client, reminder_id, user_id)
            return "Deshecho", f"↩️ Deshecho:\n{message['content']}"[:4000]

        reminders = (
            self.client
            .table("reminders")
            .select("task_id")
            .eq("id", reminder_id)
            .eq("user_id", user_id)
            .execute()
            .data
        )
        if not reminders:
            return "Ese recordatorio ya no existe.", None

        task_id = reminders[0]["task_id"]
        task = (
            self.client
            .table("tasks")
            .select("title, status")
            .eq("id", task_id)
            .execute()
            .data[0]
        )

        if action == "done" or task["status"] == "completed":
            self._complete(task_id)
            return "Hecho", f"✅ Hecho: {task['title']}"

        label, delay = SNOOZE_OPTIONS[action]
        self._snooze(task_id, user_id, delay)
        return f"Pospuesto {label}", f"💤 Pospuesto {label}: {task['title']}"

    def _complete(self, task_id: str):
        # Si la tarea se repite, solo termina este aviso y no la serie.
        repeats = (
            self.client
            .table("reminders")
            .select("id")
            .eq("task_id", task_id)
            .eq("status", "pending")
            .not_.is_("repeat", "null")
            .execute()
            .data
        )
        if not repeats:
            (
                self.client
                .table("tasks")
                .update({"status": "completed"})
                .eq("id", task_id)
                .execute()
            )

    def _snooze(self, task_id: str, user_id: str, delay: timedelta):
        # Sin segundos: pulsar dos veces seguidas da la misma hora y la
        # restricción única evita un segundo aviso.
        remind_at = (datetime.now(timezone.utc) + delay).replace(
            second=0, microsecond=0
        )
        try:
            (
                self.client
                .table("reminders")
                .insert({
                    "task_id": task_id,
                    "user_id": user_id,
                    "remind_at": remind_at.isoformat(),
                    "channel": "telegram",
                    "status": "pending",
                })
                .execute()
            )
        except APIError as error:
            if error.code != "23505":
                raise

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

import json
import logging
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from apps.backend.app.core.security import get_current_user
from apps.backend.app.main import app
from apps.backend.app.services import telegram_service
from apps.backend.app.services.telegram_service import hash_link_code
from apps.backend.app.workers import reminder_worker
from apps.backend.app.workers.reminder_processor import (
    PermanentDeliveryError,
    ReminderProcessor,
    RetryableDeliveryError,
    UnknownDeliveryResultError,
)
from apps.backend.app.workers.telegram import (
    ChannelDelivery,
    TelegramBot,
    TelegramInbox,
)


CHAT_ID = 555
TASK_ID = "00000000-0000-0000-0000-0000000000aa"
REMINDER = {"id": "reminder-1", "task_id": TASK_ID, "channel": "telegram"}


class FakeTelegram:
    def __init__(self, updates=(), status_code=200, error=None):
        self.updates = list(updates)
        self.status_code = status_code
        self.error = error
        self.sent = []
        self.offsets = []
        self.calls = []
        self.bot = TelegramBot(
            "test-token", transport=httpx.MockTransport(self._handle)
        )

    def _handle(self, request):
        payload = json.loads(request.content)
        if request.url.path == "/bottest-token/getUpdates":
            self.offsets.append(payload.get("offset"))
            return httpx.Response(200, json={"ok": True, "result": self.updates})

        method = request.url.path.removeprefix("/bottest-token/")
        if method != "sendMessage":
            self.calls.append((method, payload))
            return httpx.Response(200, json={"ok": True, "result": True})
        if self.error:
            raise self.error
        if self.status_code != 200:
            return httpx.Response(self.status_code, json={"ok": False})
        self.sent.append(payload)
        return httpx.Response(200, json={"ok": True, "result": {}})


def start_update(text, update_id=1, chat_id=CHAT_ID, chat_type="private"):
    return {
        "update_id": update_id,
        "message": {"chat": {"id": chat_id, "type": chat_type}, "text": text},
    }


def seed_recipient(client, user_id, linked=True):
    client.seed(
        "tasks", [{"id": TASK_ID, "title": "Pagar la luz", "user_id": user_id,
          "status": "pending"}]
    )
    if linked:
        client.seed("telegram_accounts", [{
            "user_id": user_id,
            "chat_id": CHAT_ID,
            "linked_at": "2026-12-24T00:00:00+00:00",
        }])


def seed_code(client, user_id, code="code", minutes=5):
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=minutes)
    client.seed("telegram_link_codes", [{
        "user_id": user_id,
        "code_hash": hash_link_code(code),
        "expires_at": expires_at.isoformat(),
    }])


def test_link_endpoint_stores_only_the_hash_and_the_bot_links_the_chat(
    client, user_a, fake_supabase_client, monkeypatch
):
    monkeypatch.setattr(telegram_service, "TELEGRAM_BOT_USERNAME", "ikaros_bot")
    app.dependency_overrides[get_current_user] = lambda: user_a

    assert client.get("/telegram").json() == {"linked": False, "linked_at": None}

    client.post("/telegram/link")
    url = urlparse(client.post("/telegram/link").json()["url"])
    code = parse_qs(url.query)["start"][0]
    [stored] = fake_supabase_client.tables["telegram_link_codes"]

    assert (url.netloc, url.path) == ("t.me", "/ikaros_bot")
    assert len(code) <= 64
    assert code not in str(stored)

    telegram = FakeTelegram([start_update(f"/start {code}")])
    TelegramInbox(fake_supabase_client, telegram.bot).process_updates()

    assert client.get("/telegram").json()["linked"] is True
    assert fake_supabase_client.tables["telegram_link_codes"] == []
    assert telegram.sent[0]["chat_id"] == CHAT_ID

    assert client.delete("/telegram").status_code == 204
    assert client.get("/telegram").json()["linked"] is False


def test_link_endpoint_requires_bot_configuration(client, user_a, monkeypatch):
    monkeypatch.setattr(telegram_service, "TELEGRAM_BOT_USERNAME", "")
    app.dependency_overrides[get_current_user] = lambda: user_a

    assert client.post("/telegram/link").status_code == 503


@pytest.mark.parametrize(
    ("text", "minutes", "chat_type"),
    [
        ("/start wrong", 5, "private"),
        ("/start code", -1, "private"),
        ("/start", 5, "private"),
        ("code", 5, "private"),
        ("/start code", 5, "group"),
    ],
)
def test_linker_rejects_invalid_messages(
    fake_supabase_client, user_a, text, minutes, chat_type
):
    seed_code(fake_supabase_client, user_a["id"], minutes=minutes)
    telegram = FakeTelegram([start_update(text, chat_type=chat_type)])

    TelegramInbox(fake_supabase_client, telegram.bot).process_updates()

    assert not fake_supabase_client.tables.get("telegram_accounts")


def test_linking_a_chat_again_moves_it_to_the_new_account(
    fake_supabase_client, user_a, user_b
):
    seed_recipient(fake_supabase_client, user_a["id"])
    seed_code(fake_supabase_client, user_b["id"])
    telegram = FakeTelegram([start_update("/start code")])

    TelegramInbox(fake_supabase_client, telegram.bot).process_updates()

    [account] = fake_supabase_client.tables["telegram_accounts"]
    assert (account["user_id"], account["chat_id"]) == (user_b["id"], CHAT_ID)


def test_linker_confirms_processed_updates_even_if_one_fails(
    fake_supabase_client,
):
    fake_supabase_client.execute_errors = [RuntimeError("database down")]
    telegram = FakeTelegram([
        start_update("/start code", update_id=7),
        {"update_id": 8},
    ])
    linker = TelegramInbox(fake_supabase_client, telegram.bot)

    linker.process_updates()
    linker.process_updates()

    assert telegram.offsets == [None, 9]


def test_due_reminder_is_sent_with_the_task_title(fake_supabase_client, user_a):
    seed_recipient(fake_supabase_client, user_a["id"])
    now = datetime.now(timezone.utc)
    fake_supabase_client.seed("reminders", [{
        **REMINDER,
        "remind_at": (now - timedelta(minutes=1)).isoformat(),
        "status": "pending",
        "claim_token": None,
        "retry_count": 0,
    }])
    telegram = FakeTelegram()
    delivery = ChannelDelivery(fake_supabase_client, telegram.bot)

    ReminderProcessor(
        fake_supabase_client, 10, delivery=delivery
    ).process_due_reminders(now)

    [sent] = telegram.sent
    assert (sent["chat_id"], sent["text"]) == (
        CHAT_ID, "⏰ Recordatorio: Pagar la luz"
    )
    assert fake_supabase_client.tables["reminders"][0]["status"] == "sent"


@pytest.mark.parametrize(
    ("telegram", "expected", "code"),
    [
        ({"status_code": 403}, PermanentDeliveryError, "telegram_403"),
        ({"status_code": 400}, PermanentDeliveryError, "telegram_400"),
        ({"status_code": 429}, RetryableDeliveryError, "telegram_429"),
        ({"status_code": 500}, RetryableDeliveryError, "telegram_500"),
        (
            {"error": httpx.ConnectError("down")},
            RetryableDeliveryError,
            "telegram_unreachable",
        ),
        (
            {"error": httpx.ReadTimeout("slow")},
            UnknownDeliveryResultError,
            "telegram_no_response",
        ),
    ],
)
def test_delivery_classifies_telegram_failures(
    fake_supabase_client, user_a, telegram, expected, code
):
    seed_recipient(fake_supabase_client, user_a["id"])
    delivery = ChannelDelivery(fake_supabase_client, FakeTelegram(**telegram).bot)

    with pytest.raises(expected) as error:
        delivery.deliver(REMINDER, "key")

    assert error.value.error_code == code


def test_delivery_without_a_recipient_or_channel(fake_supabase_client, user_a):
    seed_recipient(fake_supabase_client, user_a["id"], linked=False)
    delivery = ChannelDelivery(fake_supabase_client, FakeTelegram().bot)

    with pytest.raises(PermanentDeliveryError):
        delivery.deliver(REMINDER, "key")
    with pytest.raises(PermanentDeliveryError):
        delivery.deliver({**REMINDER, "channel": "whatsapp"}, "key")
    with pytest.raises(RetryableDeliveryError):
        ChannelDelivery(fake_supabase_client, None).deliver(REMINDER, "key")


def test_telegram_reminder_requires_a_linked_account(
    client, user_a, fake_supabase_client
):
    app.dependency_overrides[get_current_user] = lambda: user_a
    seed_recipient(fake_supabase_client, user_a["id"], linked=False)
    body = {"remind_at": "2026-12-24T10:00:00-05:00", "channel": "telegram"}
    url = f"/tasks/{TASK_ID}/reminders"

    assert client.post(url, json=body).status_code == 409

    seed_recipient(fake_supabase_client, user_a["id"])
    assert client.post(url, json=body).status_code == 201


def test_reminder_without_timezone_is_rejected(client, user_a):
    app.dependency_overrides[get_current_user] = lambda: user_a

    response = client.post(
        f"/tasks/{TASK_ID}/reminders",
        json={"remind_at": "2026-12-24T10:00:00", "channel": "in_app"},
    )

    assert response.status_code == 422


def test_worker_keeps_running_when_a_step_fails(fake_supabase_client, monkeypatch):
    processor = Mock()
    processor.recover_expired_leases.side_effect = httpx.ConnectError("down")
    monkeypatch.setattr(
        reminder_worker, "create_worker_client", lambda: fake_supabase_client
    )
    monkeypatch.setattr(
        reminder_worker, "ReminderProcessor", Mock(return_value=processor)
    )
    monkeypatch.setattr(reminder_worker, "TELEGRAM_BOT_TOKEN", None)
    monkeypatch.setattr(
        reminder_worker.time, "sleep", Mock(side_effect=[None, KeyboardInterrupt])
    )

    reminder_worker.run_worker()

    assert processor.process_due_reminders.call_count == 2


def test_bot_token_is_not_logged(caplog):
    caplog.set_level(logging.INFO)

    FakeTelegram().bot.send_message(CHAT_ID, "hola")

    assert "test-token" not in caplog.text

from datetime import datetime, timedelta, timezone

import pytest
from postgrest import APIError

from apps.backend.app.core.security import get_current_user
from apps.backend.app.main import app
from apps.backend.app.routers import worker
from apps.backend.app.services.recurrence import next_occurrence
from apps.backend.app.workers import reminder_worker
from apps.backend.app.workers.reminder_processor import ReminderProcessor
from apps.backend.app.workers.telegram import ChannelDelivery, TelegramInbox
from tests.test_telegram import CHAT_ID, TASK_ID, FakeTelegram, seed_recipient


REMINDER_ID = "00000000-0000-0000-0000-0000000000bb"
NOW = datetime(2026, 12, 24, 15, 0, tzinfo=timezone.utc)


def seed_repeating(client, user_id, **overrides):
    client.seed("reminders", [{
        "id": REMINDER_ID,
        "task_id": TASK_ID,
        "user_id": user_id,
        "remind_at": NOW.isoformat(),
        "status": "pending",
        "channel": "telegram",
        "claim_token": None,
        "repeat": "daily",
        "time_zone": "America/Lima",
        "repeat_day": 24,
        **overrides,
    }])


def press(client, telegram, action, chat_id=CHAT_ID):
    TelegramInbox(client, telegram.bot).handle({
        "update_id": 1,
        "callback_query": {
            "id": "query",
            "data": f"{action}:{REMINDER_ID}",
            "message": {"message_id": 9, "chat": {"id": chat_id}},
        },
    })


@pytest.mark.parametrize(
    ("repeat", "zone", "day", "start", "after", "expected"),
    [
        ("daily", "America/Lima", 24, "2026-12-24T10:00-05:00",
         "2026-12-24T10:00-05:00", "2026-12-25T10:00-05:00"),
        ("weekly", "America/Lima", 24, "2026-12-24T10:00-05:00",
         "2026-12-24T10:01-05:00", "2026-12-31T10:00-05:00"),
        # Tras una caída no se acumulan los avisos perdidos.
        ("daily", "America/Lima", 24, "2026-12-24T10:00-05:00",
         "2026-12-28T12:00-05:00", "2026-12-29T10:00-05:00"),
        # El 31 pasa a 28 en febrero y vuelve a 31 en marzo.
        ("monthly", "America/Lima", 31, "2027-01-31T21:00-05:00",
         "2027-01-31T21:00-05:00", "2027-02-28T21:00-05:00"),
        ("monthly", "America/Lima", 31, "2027-02-28T21:00-05:00",
         "2027-02-28T21:00-05:00", "2027-03-31T21:00-05:00"),
        ("monthly", "America/Lima", 5, "2026-12-05T21:00-05:00",
         "2026-12-05T21:00-05:00", "2027-01-05T21:00-05:00"),
        # Con cambio de horario se conserva la hora local.
        ("daily", "Europe/Madrid", 27, "2027-03-27T09:00+01:00",
         "2027-03-27T09:00+01:00", "2027-03-28T09:00+02:00"),
    ],
)
def test_next_occurrence(repeat, zone, day, start, after, expected):
    result = next_occurrence(
        datetime.fromisoformat(start), repeat, zone, day,
        datetime.fromisoformat(after),
    )

    assert result == datetime.fromisoformat(expected)


def test_api_creates_changes_and_stops_a_repetition(
    client, user_a, fake_supabase_client
):
    app.dependency_overrides[get_current_user] = lambda: user_a
    seed_recipient(fake_supabase_client, user_a["id"])
    created = client.post(f"/tasks/{TASK_ID}/reminders", json={
        # En UTC ya es día 1; en Lima todavía es 31.
        "remind_at": "2027-02-01T02:00:00Z",
        "channel": "telegram",
        "repeat": "monthly",
        "time_zone": "America/Lima",
    })
    [row] = fake_supabase_client.tables["reminders"]

    assert created.status_code == 201
    assert created.json()["repeat"] == "monthly"
    assert row["repeat_day"] == 31

    url = f"/reminders/{created.json()['id']}"
    moved = client.put(url, json={"remind_at": "2027-02-10T15:00:00Z"})
    [row] = fake_supabase_client.tables["reminders"]
    assert moved.json()["repeat"] == "monthly"
    assert row["repeat_day"] == 10

    assert client.put(url, json={"repeat": None}).json()["repeat"] is None


@pytest.mark.parametrize(
    "fields",
    [
        {"repeat": "daily"},
        {"repeat": "daily", "time_zone": "Lima/Peru"},
        {"repeat": "hourly", "time_zone": "America/Lima"},
    ],
)
def test_api_rejects_an_invalid_repetition(client, user_a, fields):
    app.dependency_overrides[get_current_user] = lambda: user_a

    response = client.post(
        f"/tasks/{TASK_ID}/reminders",
        json={"remind_at": "2027-02-01T02:00:00Z", **fields},
    )

    assert response.status_code == 422


@pytest.mark.parametrize("status", ["pending", "processing", "sent", "failed"])
def test_a_due_repetition_creates_the_next_reminder_once(
    fake_supabase_client, user_a, status
):
    seed_repeating(fake_supabase_client, user_a["id"], status=status)
    processor = ReminderProcessor(fake_supabase_client, 10)

    processor.schedule_repeats(NOW)
    processor.schedule_repeats(NOW)

    current, following = fake_supabase_client.tables["reminders"]
    assert current["repeat"] is None
    assert current["status"] == status
    assert following["status"] == "pending"
    assert following["repeat"] == "daily"
    assert following["user_id"] == user_a["id"]
    assert datetime.fromisoformat(following["remind_at"]) == (
        NOW + timedelta(days=1)
    )


def test_a_cancelled_or_future_repetition_creates_nothing(
    fake_supabase_client, user_a
):
    processor = ReminderProcessor(fake_supabase_client, 10)

    seed_repeating(fake_supabase_client, user_a["id"], status="cancelled")
    processor.schedule_repeats(NOW)
    assert len(fake_supabase_client.tables["reminders"]) == 1

    seed_repeating(fake_supabase_client, user_a["id"])
    processor.schedule_repeats(NOW - timedelta(minutes=1))
    assert len(fake_supabase_client.tables["reminders"]) == 1


def test_the_series_continues_in_a_reminder_that_already_exists(
    fake_supabase_client, user_a
):
    seed_repeating(fake_supabase_client, user_a["id"])
    existing = {
        **fake_supabase_client.tables["reminders"][0],
        "id": "existing",
        "remind_at": (NOW + timedelta(days=1)).isoformat(),
        "repeat": None,
    }
    fake_supabase_client.tables["reminders"].append(existing)
    fake_supabase_client.execute_errors = [None, APIError({"code": "23505"})]

    ReminderProcessor(fake_supabase_client, 10).schedule_repeats(NOW)

    current, following = fake_supabase_client.tables["reminders"]
    assert current["repeat"] is None
    assert following["repeat"] == "daily"


def test_a_failed_insert_keeps_the_series_for_the_next_cycle(
    fake_supabase_client, user_a
):
    seed_repeating(fake_supabase_client, user_a["id"])
    fake_supabase_client.execute_errors = [None, RuntimeError("down")]
    processor = ReminderProcessor(fake_supabase_client, 10)

    processor.schedule_repeats(NOW)
    assert fake_supabase_client.tables["reminders"][0]["repeat"] == "daily"

    processor.schedule_repeats(NOW)
    assert len(fake_supabase_client.tables["reminders"]) == 2


def test_a_completed_task_is_not_announced_and_ends_the_series(
    fake_supabase_client, user_a
):
    seed_recipient(fake_supabase_client, user_a["id"])
    fake_supabase_client.tables["tasks"][0]["status"] = "completed"
    seed_repeating(fake_supabase_client, user_a["id"])
    telegram = FakeTelegram()
    processor = ReminderProcessor(
        fake_supabase_client,
        10,
        delivery=ChannelDelivery(fake_supabase_client, telegram.bot),
    )

    processor.cancel_completed_tasks(NOW)
    processor.schedule_repeats(NOW)
    processor.process_due_reminders(NOW)

    [reminder] = fake_supabase_client.tables["reminders"]
    assert reminder["status"] == "cancelled"
    assert telegram.sent == []


def test_done_completes_a_task_that_does_not_repeat(fake_supabase_client, user_a):
    seed_recipient(fake_supabase_client, user_a["id"])
    seed_repeating(
        fake_supabase_client, user_a["id"], status="sent", repeat=None
    )
    telegram = FakeTelegram()

    press(fake_supabase_client, telegram, "done")

    assert fake_supabase_client.tables["tasks"][0]["status"] == "completed"
    assert dict(telegram.calls)["editMessageText"] == {
        "chat_id": CHAT_ID, "message_id": 9, "text": "✅ Hecho: Pagar la luz",
    }


def test_done_keeps_a_repeating_task_open(fake_supabase_client, user_a):
    seed_recipient(fake_supabase_client, user_a["id"])
    seed_repeating(fake_supabase_client, user_a["id"])

    press(fake_supabase_client, FakeTelegram(), "done")

    assert fake_supabase_client.tables["tasks"][0]["status"] == "pending"


def test_snooze_creates_one_reminder_without_repetition(
    fake_supabase_client, user_a
):
    seed_recipient(fake_supabase_client, user_a["id"])
    seed_repeating(fake_supabase_client, user_a["id"], status="sent")
    telegram = FakeTelegram()

    press(fake_supabase_client, telegram, "1h")

    _, snoozed = fake_supabase_client.tables["reminders"]
    delay = datetime.fromisoformat(snoozed["remind_at"]) - datetime.now(
        timezone.utc
    )
    assert timedelta(minutes=58) < delay <= timedelta(hours=1)
    assert snoozed.get("repeat") is None

    # Segunda pulsación: la base rechaza el duplicado y no es un error.
    fake_supabase_client.execute_errors = [
        None, None, None, APIError({"code": "23505"}),
    ]
    press(fake_supabase_client, telegram, "1h")
    assert len(fake_supabase_client.tables["reminders"]) == 2
    assert telegram.calls[-2][1]["text"] == "Pospuesto 1 hora"


def test_buttons_only_work_from_the_linked_chat(
    fake_supabase_client, user_a, user_b
):
    seed_recipient(fake_supabase_client, user_a["id"])
    fake_supabase_client.tables["telegram_accounts"].append(
        {"user_id": user_b["id"], "chat_id": 777}
    )
    seed_repeating(
        fake_supabase_client, user_a["id"], status="sent", repeat=None
    )

    for chat_id in (777, 888):
        press(fake_supabase_client, FakeTelegram(), "done", chat_id=chat_id)
        press(fake_supabase_client, FakeTelegram(), "1h", chat_id=chat_id)

    assert fake_supabase_client.tables["tasks"][0]["status"] == "pending"
    assert len(fake_supabase_client.tables["reminders"]) == 1


def test_webhook_is_registered_once_and_requires_its_secret(
    client, fake_supabase_client, monkeypatch
):
    telegram = FakeTelegram()
    monkeypatch.setattr(
        reminder_worker, "create_worker_client", lambda: fake_supabase_client
    )
    monkeypatch.setattr(reminder_worker, "TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setattr(reminder_worker, "TelegramBot", lambda _: telegram.bot)
    monkeypatch.setattr(
        reminder_worker, "TELEGRAM_WEBHOOK_URL", "https://api.test/worker/telegram"
    )
    cycle = reminder_worker.ReminderCycle()
    monkeypatch.setattr(worker, "_get_cycle", lambda: cycle)

    cycle.run()
    cycle.run()
    [(method, payload)] = telegram.calls
    assert method == "setWebhook"
    assert payload["url"] == "https://api.test/worker/telegram"
    assert telegram.offsets == []

    update = {
        "update_id": 1,
        "message": {"chat": {"id": CHAT_ID, "type": "private"}, "text": "/start"},
    }
    header = "X-Telegram-Bot-Api-Secret-Token"
    assert client.post("/worker/telegram", json=update).status_code == 403
    assert client.post(
        "/worker/telegram", json=update, headers={header: "wrong"}
    ).status_code == 403
    assert telegram.sent == []

    assert client.post(
        "/worker/telegram", json=update, headers={header: payload["secret_token"]}
    ).status_code == 204
    assert len(telegram.sent) == 1

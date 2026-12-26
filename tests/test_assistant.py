import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest

from apps.backend.app.core.security import get_current_user
from apps.backend.app.main import app
from apps.backend.app.routers import worker
from apps.backend.app.services import assistant_service
from apps.backend.app.services.ai_service import WorkersAi
from apps.backend.app.services.assistant_service import (
    Assistant,
    get_assistant,
    format_moment,
)
from apps.backend.app.workers import telegram as telegram_worker
from apps.backend.app.workers.telegram import TelegramInbox
from tests.test_telegram import CHAT_ID, FakeTelegram, start_update


LIMA = ZoneInfo("America/Lima")
URL = "/assistant/messages"


class FakeAi:
    """Cloudflare simulado: responde en orden lo que se le prepara."""

    def __init__(self):
        self.answers = []
        self.requests = []
        self.ai = WorkersAi("cuenta", "clave", httpx.MockTransport(self._handle))

    def _handle(self, request):
        self.requests.append(json.loads(request.content))
        self.headers = request.headers
        self.url = str(request.url)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, httpx.Response):
            return answer
        return httpx.Response(200, json={"choices": [{"message": answer}]})

    def will_call(self, *calls, content=None):
        self.answers.append({"content": content, "tool_calls": [
            {"id": str(index), "type": "function", "function": {
                "name": name, "arguments": json.dumps(arguments),
            }}
            for index, (name, arguments) in enumerate(calls)
        ]})

    def will_say(self, text):
        self.answers.append({"content": text})


@pytest.fixture
def ai():
    return FakeAi()


@pytest.fixture
def api(client, user_a, ai):
    app.dependency_overrides[get_current_user] = lambda: user_a
    app.dependency_overrides[get_assistant] = lambda: Assistant(ai.ai)
    return client


def send(api, text="hola", time_zone="America/Lima"):
    return api.post(URL, json={"text": text, "time_zone": time_zone})


def tomorrow():
    return (datetime.now(LIMA) + timedelta(days=1)).strftime("%Y-%m-%d")


def freeze(monkeypatch, now):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.replace(tzinfo=LIMA).astimezone(tz)

    monkeypatch.setattr(assistant_service, "datetime", Clock)


def link(user):
    user["client"].seed("telegram_accounts", [{
        "user_id": user["id"], "chat_id": CHAT_ID,
        "linked_at": "2026-12-24T00:00:00+00:00",
    }])


def test_creates_a_repeating_reminder_in_local_time(api, ai, user_a):
    link(user_a)
    ai.will_call(("create_reminder", {
        "title": "Pagar la luz", "day": tomorrow(), "time": "09:00",
        "repeat": "monthly",
    }))

    question, answer = send(api, "recuérdame pagar la luz").json()

    assert question["content"] == "recuérdame pagar la luz"
    assert answer["content"] == (
        "Recordatorio creado: Pagar la luz, mañana a las 09:00, cada mes."
    )
    assert answer["can_undo"] is True
    tables = user_a["client"].tables
    reminder = tables["reminders"][0]
    assert reminder["task_id"] == tables["tasks"][0]["id"]
    assert reminder["user_id"] == user_a["id"]
    assert reminder["channel"] == "telegram"
    assert reminder["repeat"] == "monthly"
    assert reminder["time_zone"] == "America/Lima"
    moment = datetime.fromisoformat(reminder["remind_at"]).astimezone(LIMA)
    assert (moment.strftime("%Y-%m-%d"), moment.hour) == (tomorrow(), 9)


@pytest.mark.parametrize("now, day, expected", [
    (datetime(2026, 12, 26, 11, 0), 31, "el jueves 31 de diciembre a las 09:00"),
    (datetime(2026, 12, 26, 11, 0), 26, "el martes 26 de enero de 2027 a las 09:00"),
    (datetime(2026, 12, 26, 8, 0), 26, "hoy a las 09:00"),
    (datetime(2026, 2, 1, 8, 0), 31, "el martes 31 de marzo a las 09:00"),
])
def test_a_day_of_the_month_starts_the_next_time_it_comes(
    api, ai, user_a, monkeypatch, now, day, expected
):
    freeze(monkeypatch, now)
    ai.will_call(("create_reminder", {
        "title": "Cerrar cuentas", "day": day, "time": "09:00",
        "repeat": "monthly",
    }))

    assert send(api).json()[1]["content"].startswith(
        f"Recordatorio creado: Cerrar cuentas, {expected}, cada mes"
    )
    assert user_a["client"].tables["reminders"][0]["repeat"] == "monthly"


def test_a_day_of_the_month_alone_is_only_once(api, ai, user_a):
    ai.will_call(("create_reminder", {
        "title": "Pagar a Luis", "day": 15, "time": "10:00",
    }))
    assert "cada mes" not in send(api).json()[1]["content"]
    assert user_a["client"].tables["reminders"][0]["repeat"] is None


def test_an_hour_without_a_day_is_the_next_time_it_comes(api, ai, user_a):
    now = datetime.now(LIMA)
    for hour in ("00:00", "23:59"):
        ai.will_call(("create_reminder", {"title": "Regar", "time": hour}))
        send(api)
    for reminder in user_a["client"].tables["reminders"]:
        wait = datetime.fromisoformat(reminder["remind_at"]) - now
        assert timedelta(0) < wait <= timedelta(days=1)


@pytest.mark.parametrize("day, expected", [
    ("hoy", "hoy"),
    ("Mañana", "mañana"),
    ("pasado mañana", "el lunes 28 de diciembre"),
    ("lunes", "el lunes 28 de diciembre"),
    ("miercoles", "el miércoles 30 de diciembre"),
    # Es sábado a las 11: a las 18:00 todavía es hoy.
    ("sábado", "hoy"),
    ("15", "el viernes 15 de enero de 2027"),
    ("2027-03-03", "el miércoles 3 de marzo de 2027"),
    ("sin día", "hoy"),
])
def test_the_program_works_out_the_spoken_day(
    api, ai, monkeypatch, day, expected
):
    freeze(monkeypatch, datetime(2026, 12, 26, 11, 0))
    ai.will_call(("create_reminder", {
        "title": "Llamar", "day": day, "time": "18:00",
    }))
    assert send(api).json()[1]["content"].startswith(
        f"Recordatorio creado: Llamar, {expected} a las 18:00."
    )


def test_midnight_today_is_the_coming_night(api, ai):
    ai.will_call(("create_reminder", {
        "title": "Cerrar", "day": "hoy", "time": "00:00",
    }))
    assert "mañana a las 00:00" in send(api).json()[1]["content"]


@pytest.mark.parametrize("repeat", ["weekly", "monthly"])
def test_a_repeating_reminder_without_a_day_asks_for_it(
    api, ai, user_a, repeat
):
    ai.will_call(("create_reminder", {
        "title": "Reporte", "day": "sin día", "time": "08:00", "repeat": repeat,
    }))
    assert "¿Qué día" in send(api).json()[1]["content"]
    assert not user_a["client"].tables.get("tasks")


def test_moving_only_the_hour_keeps_the_day(api, ai, user_a):
    seed_pending(user_a)
    reminder = user_a["client"].tables["reminders"][0]
    reminder.update(repeat=None, time_zone=None)
    before = datetime.fromisoformat(reminder["remind_at"]).astimezone(LIMA)
    ai.will_call(("move_reminder", {
        "number": 1, "day": "sin día", "time": "23:58",
    }))
    send(api, "mejor a las 11:58 de la noche")
    after = datetime.fromisoformat(reminder["remind_at"]).astimezone(LIMA)
    assert after.date() == before.date()
    assert (after.hour, after.minute) == (23, 58)


def test_a_repeating_reminder_never_starts_in_the_past(api, ai, user_a):
    yesterday = (datetime.now(LIMA) - timedelta(days=1)).strftime("%Y-%m-%d")
    ai.will_call(("create_reminder", {
        "title": "Regar", "day": yesterday, "time": "09:00", "repeat": "weekly",
    }))
    assert "cada semana" in send(api).json()[1]["content"]
    first = datetime.fromisoformat(
        user_a["client"].tables["reminders"][0]["remind_at"]
    )
    assert timedelta(days=5) < first - datetime.now(LIMA) < timedelta(days=7)


@pytest.mark.parametrize("text, seen", [
    ("cada 15 de cada mes debo pagar", "el 15 de cada mes debo pagar"),
    ("cada 5 depositar", "el 5 de cada mes depositar"),
    ("cada 15 días lavar", "cada 15 días lavar"),
    ("cada 2 semanas", "cada 2 semanas"),
    ("cada 8 horas", "cada 8 horas"),
    ("cada 7 días regar", "cada semana regar"),
    ("cada día 5", "cada día 5"),
])
def test_each_day_number_is_explained_to_the_model(api, ai, text, seen):
    ai.will_say("Hola.")
    assert send(api, text).json()[0]["content"] == text
    assert ai.requests[0]["messages"][-1]["content"] == seen


def test_without_telegram_the_reminder_stays_in_the_app(api, ai, user_a):
    ai.will_call(("create_reminder", {
        "title": "Llamar", "day": tomorrow(), "time": "09:00",
    }))

    answer = send(api).json()[1]

    assert user_a["client"].tables["reminders"][0]["channel"] == "in_app"
    assert "Vincula Telegram" in answer["content"]


def test_one_message_can_do_several_things(api, ai, user_a):
    ai.will_call(
        ("create_task", {"title": "Comprar pan", "due_date": tomorrow()}),
        ("create_note", {"title": "Wifi", "content": "girasol22"}),
    )

    answer = send(api).json()[1]

    assert answer["content"] == (
        "Tarea creada: Comprar pan, vence mañana a las 23:59.\n"
        "Nota guardada: Wifi."
    )
    assert user_a["client"].tables["notes"][0]["content"] == "girasol22"


def test_undo_deletes_everything_created_only_once(api, ai, user_a):
    ai.will_call(
        ("create_task", {"title": "Comprar pan"}),
        ("create_note", {"title": "Wifi", "content": "girasol22"}),
    )
    message_id = send(api).json()[1]["id"]

    undone = api.post(f"{URL}/{message_id}/undo")

    assert undone.json()["undone"] is True
    assert undone.json()["can_undo"] is False
    assert user_a["client"].tables["tasks"] == []
    assert user_a["client"].tables["notes"] == []
    assert api.post(f"{URL}/{message_id}/undo").status_code == 200


def test_undo_works_when_the_task_was_already_deleted(api, ai, user_a):
    ai.will_call(("create_task", {"title": "Comprar pan"}))
    message_id = send(api).json()[1]["id"]
    user_a["client"].seed("tasks", [])

    assert api.post(f"{URL}/{message_id}/undo").json()["undone"] is True


def test_undo_rejects_messages_of_other_users(api, ai, user_a, user_b):
    ai.will_call(("create_task", {"title": "Comprar pan"}))
    message_id = send(api).json()[1]["id"]
    app.dependency_overrides[get_current_user] = lambda: user_b

    assert api.post(f"{URL}/{message_id}/undo").status_code == 404
    assert len(user_a["client"].tables["tasks"]) == 1


def seed_pending(user):
    user["client"].seed("tasks", [
        {"id": "task-1", "title": "Pagar la luz", "user_id": user["id"],
         "status": "pending", "due_date": None, "created_at": "2026-12-01"},
        {"id": "task-2", "title": "De otra persona", "user_id": "otra",
         "status": "pending", "due_date": None, "created_at": "2026-12-02"},
    ])
    user["client"].seed("reminders", [
        {"id": "reminder-1", "task_id": "task-1", "user_id": user["id"],
         "status": "pending", "repeat": "daily",
         "remind_at": (datetime.now(LIMA) + timedelta(days=1)).isoformat()},
    ])


def test_the_model_sees_only_the_users_pending_tasks(api, ai, user_a):
    seed_pending(user_a)
    ai.will_say("Tienes que pagar la luz.")

    answer = send(api, "¿qué tengo?").json()[1]

    assert answer["content"] == "Tienes que pagar la luz."
    assert answer["can_undo"] is False
    prompt = ai.requests[0]["messages"][0]["content"]
    assert "1. Pagar la luz; aviso mañana a las" in prompt
    assert "cada día" in prompt
    assert "De otra persona" not in prompt


def test_complete_and_undo_restore_the_reminder(api, ai, user_a):
    seed_pending(user_a)
    ai.will_call(("complete_task", {"number": 1}))
    message_id = send(api).json()[1]["id"]
    tables = user_a["client"].tables
    assert tables["tasks"][0]["status"] == "completed"
    # El worker la cancela en su siguiente ciclo.
    tables["reminders"][0]["status"] = "cancelled"

    api.post(f"{URL}/{message_id}/undo")

    assert tables["tasks"][0]["status"] == "pending"
    assert tables["reminders"][0]["status"] == "pending"


def test_cancel_and_undo_a_reminder(api, ai, user_a):
    seed_pending(user_a)
    ai.will_call(("cancel_reminders", {"number": 1}))
    answer = send(api).json()[1]
    reminder = user_a["client"].tables["reminders"][0]
    assert answer["content"] == "Aviso cancelado: Pagar la luz."
    assert reminder["status"] == "cancelled"

    api.post(f"{URL}/{answer['id']}/undo")

    assert reminder["status"] == "pending"


def test_move_and_undo_a_repeating_reminder(api, ai, user_a):
    seed_pending(user_a)
    reminder = user_a["client"].tables["reminders"][0]
    reminder["time_zone"] = "America/Lima"
    before = datetime.fromisoformat(reminder["remind_at"])
    ai.will_call(("move_reminder", {
        "number": 1, "day": tomorrow(), "time": "23:30",
    }))

    answer = send(api, "mejor a las 11 y media").json()[1]

    assert answer["content"] == (
        "Aviso cambiado: Pagar la luz, mañana a las 23:30, cada día."
    )
    moved = datetime.fromisoformat(reminder["remind_at"]).astimezone(LIMA)
    assert (moved.hour, moved.minute) == (23, 30)
    assert reminder["repeat"] == "daily"

    api.post(f"{URL}/{answer['id']}/undo")

    assert datetime.fromisoformat(reminder["remind_at"]) == before


def test_a_reminder_for_a_known_task_does_not_repeat_the_task(api, ai, user_a):
    seed_pending(user_a)
    ai.will_call(("create_reminder", {
        "title": "Pagar", "day": tomorrow(), "time": "10:00", "number": 1,
    }))

    answer = send(api).json()[1]

    tables = user_a["client"].tables
    assert len(tables["tasks"]) == 2
    assert [row["task_id"] for row in tables["reminders"]] == ["task-1"] * 2

    api.post(f"{URL}/{answer['id']}/undo")

    assert [row["id"] for row in tables["reminders"]] == ["reminder-1"]
    assert len(tables["tasks"]) == 2


def test_several_reminders_are_not_moved_by_guessing(api, ai, user_a):
    seed_pending(user_a)
    reminders = user_a["client"].tables["reminders"]
    reminders.append({**reminders[0], "id": "reminder-2"})
    ai.will_call(("move_reminder", {
        "number": 1, "day": tomorrow(), "time": "10:00",
    }))

    assert "varios avisos" in send(api).json()[1]["content"]


@pytest.mark.parametrize("call", [
    ("move_reminder", {"number": 7, "day": "2099-01-01", "time": "09:00"}),
    ("create_reminder", {
        "title": "Pagar", "day": "2099-01-01", "time": "09:00", "number": 7,
    }),
    ("create_reminder", {"title": "Pagar", "day": "2020-01-01", "time": "09:00"}),
    ("create_reminder", {"title": "Pagar", "day": "un día de estos", "time": "09:00"}),
    ("create_reminder", {"title": "Pagar"}),
    ("create_reminder", {"title": "Pagar", "day": tomorrow()}),
    ("create_reminder", {"title": "Pagar", "day": 32, "time": "09:00"}),
    ("create_note", {"title": "Vacía", "content": "  "}),
    ("complete_task", {"number": 7}),
    ("complete_task", {"number": 0}),
    ("borrar_todo", {}),
    ("create_task", ["no", "es", "un", "objeto"]),
])
def test_bad_model_calls_change_nothing_and_ask_again(api, ai, user_a, call):
    ai.will_call(call)

    answer = send(api).json()[1]

    assert "¿" in answer["content"]
    assert answer["can_undo"] is False
    for table in ("tasks", "reminders", "notes"):
        assert not user_a["client"].tables.get(table)


def joined(name, *arguments):
    return {"content": None, "tool_calls": [{
        "id": "1", "type": "function", "function": {
            "name": name, "arguments": "".join(map(json.dumps, arguments)),
        },
    }]}


def test_calls_joined_by_the_provider_are_split(api, ai, user_a):
    ai.answers.append(joined(
        "create_reminder",
        {"title": "Reunión", "day": tomorrow(), "time": "09:00"},
        {"title": "Reunión", "day": tomorrow(), "time": "11:00"},
    ))
    assert send(api).json()[1]["content"].count("Recordatorio creado") == 2
    assert len(user_a["client"].tables["reminders"]) == 2


def test_joined_calls_of_another_tool_are_not_guessed(api, ai, user_a):
    seed_pending(user_a)
    ai.answers.append(joined(
        "create_task", {"title": "Pan"}, {"title": "Wifi", "content": "clave"}
    ))
    ai.answers.append(joined("complete_task", {"number": 1}, {"number": 1}))

    content = send(api).json()[1]["content"]
    assert content.startswith("Tarea creada: Pan.") and "¿" in content
    assert "¿" in send(api).json()[1]["content"]
    assert user_a["client"].tables["tasks"][0]["status"] == "pending"


def test_the_summary_ignores_claims_but_keeps_questions(api, ai):
    ai.will_call(
        ("create_task", {"title": "Comprar pan"}), content="¡Todo guardado!"
    )
    ai.will_call(
        ("create_task", {"title": "Comprar leche"}),
        content="¿A qué hora te aviso del dentista?",
    )

    assert send(api).json()[1]["content"] == "Tarea creada: Comprar pan."
    assert send(api).json()[1]["content"].endswith("aviso del dentista?")


def test_the_history_replays_the_tools_used(api, ai):
    ai.will_call(("create_task", {"title": "Comprar pan"}))
    ai.will_say("De nada.")
    send(api, "apunta comprar pan")
    send(api, "gracias")

    roles = [message["role"] for message in ai.requests[1]["messages"]]
    assert roles == ["system", "user", "assistant", "tool", "user"]
    _, _, assistant, tool, _ = ai.requests[1]["messages"]
    assert assistant["tool_calls"][0]["id"] == tool["tool_call_id"]
    assert tool["content"] == "Tarea creada: Comprar pan."


def test_list_is_chronological_and_can_be_cleared(api, ai):
    ai.will_say("Hola.")
    ai.will_say("Bien.")
    send(api, "uno")
    send(api, "dos")

    contents = [message["content"] for message in api.get(URL).json()]
    assert contents == ["uno", "Hola.", "dos", "Bien."]
    assert api.delete(URL).status_code == 204
    assert api.get(URL).json() == []


@pytest.mark.parametrize("answer, status_code", [
    (httpx.Response(429, json={"errors": [{"code": 3036}]}), 429),
    (httpx.Response(429, json={"errors": [{"code": 3040}]}), 504),
    (httpx.Response(500), 504),
    (httpx.Response(200, json={"choices": []}), 504),
    (httpx.ReadTimeout("lento"), 504),
])
def test_ai_failures_save_nothing(api, ai, user_a, answer, status_code):
    ai.answers.append(answer)

    assert send(api).status_code == status_code
    assert not user_a["client"].tables.get("assistant_messages")


def test_without_a_key_the_assistant_is_off(api):
    app.dependency_overrides[get_assistant] = lambda: Assistant(
        WorkersAi(None, None)
    )
    assert send(api).status_code == 503


@pytest.mark.parametrize("payload", [
    {"text": "", "time_zone": "America/Lima"},
    {"text": "   ", "time_zone": "America/Lima"},
    {"text": "a" * 2001, "time_zone": "America/Lima"},
    {"text": "hola", "time_zone": "Marte/Base"},
    {"text": "hola"},
])
def test_invalid_requests_are_rejected(api, payload):
    assert api.post(URL, json=payload).status_code == 422


def test_requires_a_session(client):
    assert client.get(URL).status_code == 401
    assert client.post(URL, json={}).status_code == 401


def test_the_key_goes_only_in_the_header(ai):
    ai.will_say("Hola.")
    ai.ai.chat([], [])
    assert ai.headers["authorization"] == "Bearer clave"
    assert "clave" not in ai.url


@pytest.mark.parametrize("moment, expected", [
    (datetime(2026, 12, 26, 20, 0), "hoy a las 20:00"),
    (datetime(2026, 12, 27, 9, 5), "mañana a las 09:05"),
    (datetime(2026, 12, 31, 9, 0), "el jueves 31 de diciembre a las 09:00"),
    (datetime(2027, 1, 5, 9, 0), "el martes 5 de enero de 2027 a las 09:00"),
])
def test_format_moment(moment, expected):
    assert format_moment(moment, datetime(2026, 12, 26, 8, 0)) == expected


# Telegram


@pytest.fixture
def telegram():
    return FakeTelegram()


@pytest.fixture
def inbox(user_a, telegram, ai):
    return TelegramInbox(
        user_a["client"], telegram.bot, assistant=Assistant(ai.ai)
    )


def test_telegram_creates_and_undoes(inbox, telegram, ai, user_a):
    link(user_a)
    ai.will_call(("create_task", {"title": "Comprar pan"}))

    inbox.handle(start_update("apunta comprar pan"))

    sent = telegram.sent[0]
    assert sent["text"] == "Tarea creada: Comprar pan."
    button = sent["reply_markup"]["inline_keyboard"][0][0]
    # Telegram admite hasta 64 bytes por botón.
    assert len(button["callback_data"].encode()) <= 64

    inbox.handle({"update_id": 2, "callback_query": {
        "id": "query", "data": button["callback_data"],
        "message": {"message_id": 9, "chat": {"id": CHAT_ID}},
    }})

    assert user_a["client"].tables["tasks"] == []
    assert telegram.calls[-1][1]["text"].startswith("↩️ Deshecho")


def test_telegram_answers_without_buttons_when_nothing_changed(
    inbox, telegram, ai, user_a
):
    link(user_a)
    ai.will_say("No tienes pendientes.")
    inbox.handle(start_update("¿qué tengo?"))
    assert telegram.sent == [{"chat_id": CHAT_ID, "text": "No tienes pendientes."}]


def test_unlinked_chats_never_reach_the_model(inbox, telegram, ai):
    inbox.handle(start_update("apunta comprar pan"))
    assert "Vincula" in telegram.sent[0]["text"]
    assert ai.requests == []


def send_photo(inbox, caption):
    inbox.handle({"message": {
        "message_id": 7, "chat": {"id": CHAT_ID, "type": "private"},
        "photo": [{"file_id": "big"}], "caption": caption,
    }})


@pytest.fixture
def saved_file(monkeypatch):
    results = [{"name": "Foto.jpg"}]
    monkeypatch.setattr(
        telegram_worker, "save_attachment", lambda *_: results[0]
    )
    return results


def test_the_text_of_a_file_goes_through_the_assistant(
    inbox, telegram, ai, user_a, saved_file
):
    link(user_a)
    ai.will_call(("create_reminder", {
        "title": "Salida de año nuevo", "day": "2099-01-01", "time": "08:00",
    }))

    send_photo(inbox, "ponme un recordatorio el 1 de enero a las 8")

    assert ai.requests[0]["messages"][-1]["content"].startswith("📎 Foto.jpg\n")
    reply = telegram.sent[0]
    assert reply["text"].startswith(
        "📎 Guardado en Archivos: Foto.jpg\n\nRecordatorio creado: Salida"
    )
    assert "todavía no puedo ver" in reply["text"]
    assert reply["reply_markup"]["inline_keyboard"][0][0]["text"] == "↩️ Deshacer"


def test_a_file_description_gets_no_extra_answer(
    inbox, telegram, ai, user_a, saved_file
):
    link(user_a)
    ai.will_say("Guardado.")
    send_photo(inbox, "Luz de diciembre")
    assert telegram.sent[0]["text"] == "📎 Guardado en Archivos: Foto.jpg"


def test_a_repeated_file_is_not_answered_again(
    inbox, telegram, ai, user_a, saved_file
):
    link(user_a)
    saved_file[0] = None
    send_photo(inbox, "recuérdame algo")
    assert telegram.sent == []
    assert ai.requests == []


def test_groups_and_messages_without_text_are_ignored(inbox, telegram, user_a):
    link(user_a)
    inbox.handle(start_update("hola", chat_type="group"))
    inbox.handle({"update_id": 3, "message": {
        "chat": {"id": CHAT_ID, "type": "private"}, "photo": [],
    }})
    assert telegram.sent == []


@pytest.mark.parametrize("answer, expected", [
    (httpx.Response(429, json={"errors": [{"code": 3036}]}), "uso gratuito"),
    (httpx.Response(500), "no respondió"),
])
def test_telegram_explains_ai_failures(
    inbox, telegram, ai, user_a, answer, expected
):
    link(user_a)
    ai.answers.append(answer)
    inbox.handle(start_update("hola"))
    assert expected in telegram.sent[0]["text"]


def test_the_webhook_confirms_even_if_processing_is_slow(
    client, monkeypatch, inbox, telegram, ai, user_a
):
    link(user_a)
    ai.will_say("Hola.")
    cycle = type("Cycle", (), {"inbox": inbox})()
    monkeypatch.setattr(worker, "_get_cycle", lambda: cycle)

    response = client.post(
        "/worker/telegram",
        json=start_update("hola"),
        headers={
            "X-Telegram-Bot-Api-Secret-Token": telegram.bot.webhook_secret
        },
    )

    assert response.status_code == 204
    assert telegram.sent[0]["text"] == "Hola."

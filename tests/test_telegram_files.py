import json

import httpx
import pytest

from apps.backend.app.workers.telegram import TelegramBot, TelegramInbox
from apps.backend.app.workers.telegram_files import find_attachment


CHAT_ID = 555


class FakeTelegram:
    def __init__(self, file_status=200):
        self.file_status = file_status
        self.replies = []
        self.requested = []
        self.bot = TelegramBot(
            "test-token", transport=httpx.MockTransport(self._handle)
        )

    def _handle(self, request):
        if request.url.path == "/file/bottest-token/files/1":
            return httpx.Response(self.file_status, content=b"contenido")

        payload = json.loads(request.content)
        if request.url.path == "/bottest-token/getFile":
            self.requested.append(payload["file_id"])
            result = {"file_path": "files/1"}
        else:
            self.replies.append(payload["text"])
            result = {}
        return httpx.Response(200, json={"ok": True, "result": result})


@pytest.fixture
def linked(fake_supabase_client, user_a):
    fake_supabase_client.seed("telegram_accounts", [{
        "user_id": user_a["id"],
        "chat_id": CHAT_ID,
        "linked_at": "2026-12-24T00:00:00+00:00",
    }])
    return fake_supabase_client


def file_message(chat_type="private", **content):
    if not content:
        content = {"document": {
            "file_id": "doc",
            "file_name": "recibo.pdf",
            "mime_type": "application/pdf",
            "file_size": 9,
        }}
    return {"message": {
        "message_id": 7,
        "chat": {"id": CHAT_ID, "type": chat_type},
        **content,
    }}


@pytest.mark.parametrize(
    ("content", "file_id", "name", "mime_type"),
    [
        (
            {"photo": [{"file_id": "small"}, {"file_id": "big"}]},
            "big", "Foto.jpg", "image/jpeg",
        ),
        (
            {"voice": {"file_id": "v", "mime_type": "audio/ogg"}},
            "v", "Nota de voz.ogg", "audio/ogg",
        ),
        (
            {"audio": {"file_id": "a", "file_name": "clase.mp3"}},
            "a", "clase.mp3", "audio/mpeg",
        ),
        ({"video": {"file_id": "m"}}, "m", "Video.mp4", "video/mp4"),
        ({"document": {"file_id": "d"}}, "d", "Archivo", None),
    ],
)
def test_attachment_of_each_kind_of_message(content, file_id, name, mime_type):
    attachment = find_attachment(content)

    assert (attachment.file_id, attachment.name, attachment.mime_type) == (
        file_id, name, mime_type
    )


def test_text_has_no_attachment():
    assert find_attachment({"text": "hola"}) is None


def test_file_is_saved_once_with_its_caption(linked, user_a):
    telegram = FakeTelegram()
    inbox = TelegramInbox(linked, telegram.bot)
    update = file_message()
    update["message"]["caption"] = "Luz de diciembre"

    inbox.handle(update)
    inbox.handle(update)

    [file] = linked.tables["files"]
    assert file["user_id"] == user_a["id"]
    assert file["caption"] == "Luz de diciembre"
    assert file["source"] == "telegram"
    assert linked.storage.files.objects == {
        f"{user_a['id']}/{file['id']}": (b"contenido", "application/pdf")
    }
    # El segundo aviso no se responde: es el mismo mensaje, repetido por Telegram.
    [reply] = telegram.replies
    assert reply.startswith("📎 Guardado en Archivos: recibo.pdf")


def test_file_over_the_telegram_limit_is_not_requested(linked):
    telegram = FakeTelegram()
    update = file_message(video={"file_id": "v", "file_size": 21 * 1024 * 1024})

    TelegramInbox(linked, telegram.bot).handle(update)

    assert telegram.requested == []
    assert "20 MB" in telegram.replies[0]


def test_file_without_space_is_not_requested(linked):
    linked.storage_total = 8
    telegram = FakeTelegram()

    TelegramInbox(linked, telegram.bot).handle(file_message())

    assert telegram.requested == []
    assert "No queda espacio" in telegram.replies[0]


def test_failed_download_asks_to_send_it_again(linked):
    telegram = FakeTelegram(file_status=500)

    TelegramInbox(linked, telegram.bot).handle(file_message())

    assert not linked.tables.get("files")
    assert linked.storage.files.objects == {}
    assert "Envíalo otra vez" in telegram.replies[0]


def test_file_from_an_unlinked_chat_or_a_group_is_not_saved(
    fake_supabase_client, linked
):
    telegram = FakeTelegram()
    inbox = TelegramInbox(linked, telegram.bot)

    inbox.handle(file_message(chat_type="group"))
    assert telegram.replies == []

    linked.seed("telegram_accounts", [])
    inbox.handle(file_message())
    assert "no está vinculado" in telegram.replies[0]
    assert not linked.tables.get("files")

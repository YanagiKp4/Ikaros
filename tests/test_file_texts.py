import base64
import io
import json
from datetime import datetime, timedelta, timezone

import httpx
import pypdfium2
import pytest
from PIL import Image

from apps.backend.app.core.security import get_current_user
from apps.backend.app.main import app
from apps.backend.app.services import file_reader
from apps.backend.app.services.ai_service import AudioTooLong, WorkersAi
from apps.backend.app.services.assistant_service import Assistant, get_assistant
from apps.backend.app.services.file_reader import (
    UnreadableFile,
    UnsupportedFile,
    read_file,
)
from apps.backend.app.services.file_text_service import (
    MAX_ATTEMPTS,
    read_next_file,
)
from tests.test_assistant import FakeAi


LONG_TEXT = "Contrato de alquiler del departamento 402. " * 10
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@pytest.fixture
def ai():
    return FakeAi()


def image_bytes(size=(40, 30), mode="RGB", kind="PNG"):
    output = io.BytesIO()
    Image.new(mode, size).save(output, kind)
    return output.getvalue()


def scanned_pdf(pages):
    output = io.BytesIO()
    first, *others = [Image.new("RGB", (200, 300), "white") for _ in range(pages)]
    first.save(output, "PDF", save_all=True, append_images=others)
    return output.getvalue()


def read(ai, tmp_path, content, name, mime_type):
    path = tmp_path / "file"
    path.write_bytes(content)
    file = {"name": name, "mime_type": mime_type, "size": len(content)}
    return read_file(ai, file, path)


@pytest.mark.parametrize("content, expected", [
    ("Clave: peñón".encode(), "Clave: peñón"),
    ("Clave: peñón".encode("cp1252"), "Clave: peñón"),
    ("Clave: peñón".encode("utf-16"), "Clave: peñón"),
    (b"Clave\x00 uno", "Clave uno"),
])
def test_text_is_read_without_the_model(ai, tmp_path, content, expected):
    reading = read(ai.ai, tmp_path, content, "nota.txt", "text/plain")

    assert (reading.summary, reading.content) == (expected, expected)
    assert ai.requests == []


def test_long_text_is_summarized_and_says_when_it_was_cut(ai, tmp_path, monkeypatch):
    monkeypatch.setattr(file_reader, "MAX_CONTENT_LENGTH", 300)
    ai.will_say("Un contrato de alquiler.")

    reading = read(ai.ai, tmp_path, LONG_TEXT.encode(), "c.md", "text/markdown")

    assert reading.summary == "Un contrato de alquiler. (Solo leí una parte.)"
    assert len(reading.content) == 300


def test_long_text_cut_in_the_middle_of_a_letter(ai, tmp_path, monkeypatch):
    monkeypatch.setattr(file_reader, "MAX_CONTENT_LENGTH", 300)
    ai.will_say("Eñes.")
    content = ("a" + "ñ" * 1000).encode()
    reading = read(ai.ai, tmp_path, content, "n.txt", "text/plain")
    assert reading.content == "a" + "ñ" * 299


def test_type_is_taken_from_the_name_when_it_is_missing(ai, tmp_path):
    reading = read(
        ai.ai, tmp_path, b"hola", "nota.txt", "application/octet-stream"
    )
    assert reading.content == "hola"


@pytest.mark.parametrize("mode", ["RGBA", "P", "L"])
def test_images_are_sent_small_and_as_jpeg(ai, tmp_path, mode):
    ai.will_say("RESUMEN: Un cuadro.\nTEXTO:\nsin texto")

    reading = read(
        ai.ai, tmp_path, image_bytes((3000, 1000), mode), "a.png", "image/png"
    )

    assert (reading.summary, reading.content) == ("Un cuadro.", "")
    url = ai.requests[0]["messages"][0]["content"][0]["image_url"]["url"]
    assert url == reading.image_url
    sent = Image.open(io.BytesIO(base64.b64decode(url.split(",")[1])))
    assert (sent.format, sent.size) == ("JPEG", (1600, 533))


def test_scanned_pdf_is_read_as_images_up_to_a_limit(ai, tmp_path, monkeypatch):
    monkeypatch.setattr(file_reader, "MAX_SCANNED_PAGES", 2)
    ai.will_say("RESUMEN: Una hoja.\nTEXTO:\nPrimera página")
    ai.will_say("RESUMEN: Una firma.\nTEXTO:\nsin texto")
    ai.will_say("Un documento escaneado.")

    reading = read(ai.ai, tmp_path, scanned_pdf(3), "e.pdf", "application/pdf")

    assert reading.content == "Primera página\n\nUna firma."
    assert reading.summary == "Un documento escaneado. (Solo leí una parte.)"


def test_blank_pdf_has_nothing_to_read(ai, tmp_path):
    output = io.BytesIO()
    document = pypdfium2.PdfDocument.new()
    document.new_page(200, 300)
    document.save(output)

    assert read(
        ai.ai, tmp_path, output.getvalue(), "v.pdf", "application/pdf"
    ) is None


@pytest.mark.parametrize("name, mime_type", [
    ("roto.pdf", "application/pdf"), ("rota.jpg", "image/jpeg"),
])
def test_damaged_file(ai, tmp_path, name, mime_type):
    with pytest.raises(UnreadableFile):
        read(ai.ai, tmp_path, b"nada de esto", name, mime_type)


@pytest.mark.parametrize("name, mime_type, size", [
    ("a.zip", "application/zip", 10),
    ("larga.ogg", "audio/ogg", file_reader.MAX_OGG_BYTES + 1),
    ("clase.mp4", "video/mp4", file_reader.MAX_AI_FILE_BYTES + 1),
])
def test_files_that_cannot_be_read(ai, tmp_path, name, mime_type, size):
    with pytest.raises(UnsupportedFile):
        read_file(
            ai.ai, {"name": name, "mime_type": mime_type, "size": size}, tmp_path
        )
    assert ai.requests == []


@pytest.mark.parametrize("result, expected", [
    ({"format": "markdown", "data": "# r.docx\n\nReunión"}, "Reunión"),
    ({"format": "error", "error": "corrupted"}, None),
])
def test_office_document(tmp_path, result, expected):
    requests = []

    def handle(request):
        requests.append(request)
        return httpx.Response(200, json={"result": [result]})

    ai = WorkersAi("cuenta", "clave", httpx.MockTransport(handle))
    if expected is None:
        with pytest.raises(UnreadableFile):
            read(ai, tmp_path, b"PK", "r.docx", DOCX)
    else:
        assert read(ai, tmp_path, b"PK", "r.docx", DOCX).content == expected
    assert requests[0].url.path.endswith("/ai/tomarkdown")


def test_audio_that_takes_too_long(ai, tmp_path):
    ai.answers.append(httpx.ReadTimeout("lento"))
    with pytest.raises(AudioTooLong):
        read(ai.ai, tmp_path, b"mp3", "clase.mp3", "audio/mpeg")


# Archivos pendientes, que lee el worker


@pytest.fixture
def api(client, user_a, ai):
    app.dependency_overrides[get_current_user] = lambda: user_a
    app.dependency_overrides[get_assistant] = lambda: Assistant(ai.ai)
    return client


def upload(api, user, content=b"Clave: 123", name="nota.txt", mime_type="text/plain"):
    response = api.post(
        f"/files?name={name}", content=content, headers={"Content-Type": mime_type}
    )
    assert response.status_code == 201
    text = user["client"].tables["file_texts"][-1]
    text["read_after"] = datetime.now(timezone.utc).isoformat()
    return text


def test_worker_reads_a_file_uploaded_from_the_web(api, ai, user_a):
    upload(api, user_a)
    [file] = api.get("/files").json()
    assert (file["text_status"], file["summary"]) == ("pending", None)

    read_next_file(user_a["client"], ai.ai)

    [file] = api.get("/files").json()
    assert (file["text_status"], file["summary"]) == ("ready", "Clave: 123")
    assert api.get(f"/files/{file['id']}/text").json() == {"content": "Clave: 123"}


def test_text_of_another_user_is_not_shown(api, user_a, user_b):
    text = upload(api, user_a)
    app.dependency_overrides[get_current_user] = lambda: {
        **user_b, "client": user_a["client"]
    }
    assert api.get(f"/files/{text['file_id']}/text").status_code == 404


def test_worker_waits_for_whoever_is_reading_the_file(api, ai, user_a):
    text = upload(api, user_a)
    later = datetime.now(timezone.utc) + timedelta(minutes=1)
    text["read_after"] = later.isoformat()

    read_next_file(user_a["client"], ai.ai)

    assert text["status"] == "pending"


def test_worker_gives_up_after_several_failures(api, ai, user_a):
    text = upload(api, user_a, image_bytes(), "a.png", "image/png")

    for _ in range(MAX_ATTEMPTS):
        ai.answers.append(httpx.Response(500))
        read_next_file(user_a["client"], ai.ai)
        assert text["status"] == "pending"
        text["read_after"] = datetime.now(timezone.utc).isoformat()

    read_next_file(user_a["client"], ai.ai)
    assert text["status"] == "failed"
    assert len(ai.requests) == MAX_ATTEMPTS


def test_unsupported_file_is_not_downloaded(api, ai, user_a):
    text = upload(api, user_a, b"PK", "a.zip", "application/zip")
    user_a["client"].storage.files.error = AssertionError("no se debe descargar")

    read_next_file(user_a["client"], ai.ai)

    assert text["status"] == "unsupported"


# Archivos adjuntos en el asistente de la web


def attach(api, text="", **params):
    return api.post(
        "/assistant/messages/file",
        params={
            "name": "recibo.txt", "time_zone": "America/Lima", "text": text, **params,
        },
        content=b"Luz: vence el 08/01/2099",
        headers={"Content-Type": "text/plain"},
    )


def test_file_attached_in_the_web_creates_and_undoes(api, ai, user_a):
    ai.will_call(("remind_file_date", {
        "title": "Pagar la luz", "day": "2099-01-08", "due_time": "10:30",
    }))

    question, answer = attach(api, " luz ").json()

    assert question["content"] == "📎 recibo.txt\nluz"
    assert answer["content"].startswith(
        "Luz: vence el 08/01/2099\nRecordatorio creado: Pagar la luz, "
        "el jueves 8 de enero de 2099 a las 09:30"
    )
    assert answer["content"].endswith(" Es a las 10:30.")
    tables = user_a["client"].tables
    assert tables["files"][0]["caption"] == "luz"
    due = datetime.fromisoformat(tables["tasks"][0]["due_date"])
    assert due.astimezone(timezone.utc).hour == 15

    api.post(f"/assistant/messages/{answer['id']}/undo")
    assert user_a["client"].tables["tasks"] == []
    assert len(tables["files"]) == 1


def test_past_date_in_a_file_is_ignored_unless_asked(api, ai, user_a):
    old = ("remind_file_date", {"title": "Pagar la luz", "day": "2020-01-08"})
    ai.will_call(old)
    assert attach(api).json()[1]["content"] == "Luz: vence el 08/01/2099"

    ai.will_call(old)
    assert "ya pasó" in attach(api, "avísame").json()[1]["content"]
    assert not user_a["client"].tables.get("tasks")


def test_question_about_a_file_is_answered_without_its_summary(api, ai):
    ai.will_say("Vence el 8 de enero.")
    assert attach(api, "¿cuándo vence?").json()[1]["content"] == (
        "Vence el 8 de enero."
    )


@pytest.mark.parametrize("params", [{"time_zone": "Marte"}, {"text": "a" * 2001}])
def test_invalid_attachment_is_not_saved(api, user_a, params):
    assert attach(api, **params).status_code == 422
    assert not user_a["client"].tables.get("files")


def test_file_stays_saved_when_the_quota_ends(api, ai, user_a):
    ai.answers.append(httpx.Response(429, json={"errors": [{"code": 3036}]}))
    assert attach(api, "avísame").status_code == 429
    assert len(user_a["client"].tables["files"]) == 1


def test_long_file_is_cut_for_the_assistant(api, ai, user_a):
    user_a["client"].storage_total = 100_000
    ai.will_say("Un texto largo.")
    ai.will_say("Guardado.")
    api.post(
        "/assistant/messages/file",
        params={"name": "l.txt", "time_zone": "America/Lima"},
        content=b"a" * 50_000,
        headers={"Content-Type": "text/plain"},
    )
    assert len(json.dumps(ai.requests[1]["messages"][-1])) < 13_000

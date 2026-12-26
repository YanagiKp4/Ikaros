from types import SimpleNamespace

import httpx
import pytest
from postgrest import APIError

from apps.backend.app.core.security import get_current_user
from apps.backend.app.db.supabase import create_authenticated_client
from apps.backend.app.main import app
from apps.backend.app.routers import files as files_router
from apps.backend.app.routers import worker


FILE_ID = "00000000-0000-0000-0000-000000000011"


@pytest.fixture
def signed_in(user_a):
    app.dependency_overrides[get_current_user] = lambda: user_a
    return user_a


@pytest.fixture
def bucket(fake_supabase_client):
    return fake_supabase_client.storage.files


def upload(client, name="recibo.pdf", content=b"%PDF", mime="application/pdf"):
    return client.post(
        "/files",
        params={"name": name},
        content=content,
        headers={"Content-Type": mime},
    )


def seed_file(client, user_id):
    client.seed("files", [{
        "id": FILE_ID,
        "user_id": user_id,
        "name": "recibo.pdf",
        "mime_type": "application/pdf",
        "size": 4,
        "caption": None,
        "source": "web",
        "created_at": "2026-12-26T00:00:00+00:00",
    }])
    client.storage.files.objects[f"{user_id}/{FILE_ID}"] = (
        b"%PDF", "application/pdf"
    )


def test_uploaded_file_is_stored_in_the_users_folder(
    client, signed_in, fake_supabase_client, bucket
):
    response = upload(client)

    assert response.status_code == 201
    body = response.json()
    assert (body["name"], body["size"], body["source"]) == ("recibo.pdf", 4, "web")
    assert bucket.objects == {
        f"{signed_in['id']}/{body['id']}": (b"%PDF", "application/pdf")
    }
    assert client.get("/files").json() == [body]
    assert client.get("/files/usage").json() == {"used": 4, "total": 1000}


@pytest.mark.parametrize(
    ("name", "mime", "expected_name", "expected_mime"),
    [
        ("../../Año.txt", "text/plain; charset=utf-8", "Año.txt", "text/plain"),
        ("C:\\fotos\\a.png", "IMAGE/PNG", "a.png", "image/png"),
        ("a\r\nb", "no es un tipo", "ab", "application/octet-stream"),
        ("carpeta/", "", "Archivo", "application/octet-stream"),
    ],
)
def test_upload_cleans_name_and_type(
    client, signed_in, name, mime, expected_name, expected_mime
):
    body = upload(client, name=name, mime=mime).json()

    assert (body["name"], body["mime_type"]) == (expected_name, expected_mime)


def test_upload_rejects_empty_and_oversized_files(
    client, signed_in, bucket, monkeypatch
):
    monkeypatch.setattr(files_router, "MAX_FILE_BYTES", 10)

    assert upload(client, content=b"").status_code == 422
    assert upload(client, content=b"x" * 11).status_code == 413
    assert upload(client, content=b"x" * 10).status_code == 201
    assert len(bucket.objects) == 1


def test_upload_stops_before_the_storage_limit(
    client, signed_in, fake_supabase_client, bucket
):
    fake_supabase_client.storage_total = 10

    assert upload(client, content=b"x" * 10).status_code == 201
    assert upload(client, content=b"x").status_code == 507
    assert len(bucket.objects) == 1


def test_failed_insert_does_not_leave_the_content_behind(
    client, signed_in, fake_supabase_client, bucket
):
    fake_supabase_client.execute_errors = [
        APIError({"code": "XX000", "message": "detalle interno"})
    ]

    response = upload(client)

    assert response.status_code == 502
    assert "detalle interno" not in response.text
    assert bucket.objects == {}


def test_storage_failure_is_reported_without_saving_the_file(
    client, signed_in, fake_supabase_client, bucket
):
    bucket.error = httpx.ConnectError("detalle interno")

    response = upload(client)

    assert response.status_code == 502
    assert "detalle interno" not in response.text
    assert not fake_supabase_client.tables.get("files")


def test_link_opens_or_downloads_with_the_original_name(
    client, signed_in, fake_supabase_client
):
    seed_file(fake_supabase_client, signed_in["id"])
    path = f"/files/{FILE_ID}/link"

    assert client.get(path).json()["url"].endswith("?download=")
    assert client.get(path, params={"download": True}).json()["url"].endswith(
        "?download=recibo.pdf"
    )


def test_delete_removes_content_and_data(
    client, signed_in, fake_supabase_client, bucket
):
    seed_file(fake_supabase_client, signed_in["id"])

    assert client.delete(f"/files/{FILE_ID}").status_code == 204
    assert bucket.objects == {}
    assert fake_supabase_client.tables["files"] == []


def test_failed_delete_can_be_repeated(
    client, signed_in, fake_supabase_client, bucket
):
    seed_file(fake_supabase_client, signed_in["id"])
    bucket.error = httpx.ReadTimeout("")

    assert client.delete(f"/files/{FILE_ID}").status_code == 502
    assert len(fake_supabase_client.tables["files"]) == 1

    bucket.error = None
    assert client.delete(f"/files/{FILE_ID}").status_code == 204


def test_user_cannot_touch_another_users_file(
    client, signed_in, user_b, fake_supabase_client, bucket
):
    seed_file(fake_supabase_client, user_b["id"])

    assert client.get("/files").json() == []
    assert client.get(f"/files/{FILE_ID}/link").status_code == 404
    assert client.delete(f"/files/{FILE_ID}").status_code == 404
    assert len(bucket.objects) == 1


def test_files_require_authentication(client):
    assert client.get("/files").status_code == 401
    assert upload(client).status_code == 401


def test_storage_uses_the_token_of_the_user():
    client = create_authenticated_client("user-token")

    assert client.storage._headers["Authorization"] == "Bearer user-token"


def test_backup_link_requires_the_token_of_the_database(
    client, fake_supabase_client, user_a, monkeypatch
):
    seed_file(fake_supabase_client, user_a["id"])
    monkeypatch.setattr(
        worker, "_get_cycle", lambda: SimpleNamespace(client=fake_supabase_client)
    )
    path = f"/worker/files/{FILE_ID}/link"

    assert client.post(path).status_code == 403
    assert client.post(path, headers={"X-Backup-Token": "x"}).status_code == 403

    response = client.post(path, headers={"X-Backup-Token": "backup-token"})
    assert response.status_code == 200
    assert f"{user_a['id']}/{FILE_ID}" in response.json()["url"]

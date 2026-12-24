import pytest
from postgrest import APIError

from apps.backend.app.core.security import get_current_user
from apps.backend.app.main import app


NOTE_A_ID = "00000000-0000-0000-0000-000000000011"
NOTE_B_ID = "00000000-0000-0000-0000-000000000022"


def note_row(note_id, user_id, **changes):
    return {
        "id": note_id,
        "user_id": user_id,
        "title": "Compras",
        "content": "Pan y café",
        "pinned": False,
        "created_at": "2026-01-01T00:00:00+00:00",
        "updated_at": "2026-01-01T00:00:00+00:00",
        **changes,
    }


@pytest.fixture
def signed_in(user_a):
    app.dependency_overrides[get_current_user] = lambda: user_a
    return user_a


def test_create_note_belongs_to_the_authenticated_user(client, signed_in):
    response = client.post(
        "/notes",
        json={"title": "Ideas", "content": "Una\n\n  dos"},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["user_id"] == signed_in["id"]
    assert body["title"] == "Ideas"
    assert body["content"] == "Una\n\n  dos"
    assert body["pinned"] is False


@pytest.mark.parametrize("body", [{"title": "Solo título"}, {"content": "x"}])
def test_create_note_needs_only_title_or_content(client, signed_in, body):
    assert client.post("/notes", json=body).status_code == 201


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"title": "  ", "content": "\n\t"},
        {"title": "x" * 101},
        {"content": "x" * 20001},
        {"title": None, "content": "x"},
        {"title": "x", "user_id": NOTE_B_ID},
    ],
)
def test_create_note_rejects_invalid_body(
    client,
    fake_supabase_client,
    signed_in,
    body,
):
    assert client.post("/notes", json=body).status_code == 422
    assert fake_supabase_client.operations == []


def test_list_returns_own_notes_with_the_latest_edit_first(
    client,
    fake_supabase_client,
    signed_in,
    user_b,
):
    newer_id = "00000000-0000-0000-0000-000000000033"
    fake_supabase_client.seed(
        "notes",
        [
            note_row(NOTE_A_ID, signed_in["id"]),
            note_row(NOTE_B_ID, user_b["id"]),
            note_row(
                newer_id,
                signed_in["id"],
                updated_at="2026-02-01T00:00:00+00:00",
            ),
        ],
    )

    response = client.get("/notes")

    assert response.status_code == 200
    assert [note["id"] for note in response.json()] == [newer_id, NOTE_A_ID]


def test_get_note_returns_the_owned_note(
    client,
    fake_supabase_client,
    signed_in,
):
    fake_supabase_client.seed("notes", [note_row(NOTE_A_ID, signed_in["id"])])

    response = client.get(f"/notes/{NOTE_A_ID}")

    assert response.status_code == 200
    assert response.json()["content"] == "Pan y café"


def test_pinning_changes_only_the_pin(client, fake_supabase_client, signed_in):
    fake_supabase_client.seed("notes", [note_row(NOTE_A_ID, signed_in["id"])])

    response = client.put(f"/notes/{NOTE_A_ID}", json={"pinned": True})

    assert response.status_code == 200
    assert response.json()["pinned"] is True
    assert response.json()["content"] == "Pan y café"
    assert fake_supabase_client.operations[-1]["payload"] == {"pinned": True}


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ({}, 400),
        ({"title": None}, 422),
        ({"user_id": NOTE_B_ID}, 422),
    ],
)
def test_update_rejects_invalid_body(client, signed_in, body, expected):
    response = client.put(f"/notes/{NOTE_A_ID}", json=body)

    assert response.status_code == expected


def test_delete_note_removes_it(client, fake_supabase_client, signed_in):
    fake_supabase_client.seed("notes", [note_row(NOTE_A_ID, signed_in["id"])])

    response = client.delete(f"/notes/{NOTE_A_ID}")

    assert response.status_code == 204
    assert fake_supabase_client.tables["notes"] == []


def test_user_cannot_touch_another_users_note(
    client,
    fake_supabase_client,
    signed_in,
    user_b,
):
    row = note_row(NOTE_B_ID, user_b["id"])
    fake_supabase_client.seed("notes", [row])
    path = f"/notes/{NOTE_B_ID}"

    assert client.get(path).status_code == 404
    assert client.put(path, json={"title": "Ajena"}).status_code == 404
    assert client.delete(path).status_code == 404
    assert fake_supabase_client.tables["notes"] == [row]


@pytest.mark.parametrize(
    ("code", "expected"),
    [("42501", 403), ("23514", 422), ("22P05", 422), ("XX000", 502)],
)
def test_database_errors_become_safe_responses(
    client,
    fake_supabase_client,
    signed_in,
    code,
    expected,
):
    fake_supabase_client.execute_errors = [
        APIError({"code": code, "message": "detalle interno"})
    ]

    response = client.put(f"/notes/{NOTE_A_ID}", json={"title": ""})

    assert response.status_code == expected
    assert "detalle interno" not in response.text


def test_notes_require_authentication(client):
    assert client.get("/notes").status_code == 401

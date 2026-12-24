from fastapi import HTTPException, status
from fastapi.encoders import jsonable_encoder
from postgrest import APIError
from supabase import Client

from apps.backend.app.schemas.note import NoteCreate, NoteUpdate


def _raise_database_error(error: APIError):
    if error.code == "42501":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para acceder a esta nota"
        ) from error

    if error.code in {"22P02", "22P05", "23514"}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Los datos de la nota no son válidos"
        ) from error

    raise HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail="Error al acceder al servicio de notas"
    ) from error


def get_notes(client: Client, user_id: str):
    try:
        response = (
            client
            .table("notes")
            .select("*")
            .eq("user_id", user_id)
            .order("updated_at", desc=True)
            .execute()
        )
    except APIError as error:
        _raise_database_error(error)

    return response.data


def get_note_by_id(client: Client, note_id: str, user_id: str):
    try:
        response = (
            client
            .table("notes")
            .select("*")
            .eq("id", note_id)
            .eq("user_id", user_id)
            .execute()
        )
    except APIError as error:
        _raise_database_error(error)

    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Note not found"
        )

    return response.data[0]


def create_note(client: Client, note: NoteCreate, user_id: str):
    data = jsonable_encoder(note)
    data["user_id"] = user_id

    try:
        response = (
            client
            .table("notes")
            .insert(data)
            .select("*")
            .execute()
        )
    except APIError as error:
        _raise_database_error(error)

    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Supabase no devolvió la nota creada"
        )

    return response.data[0]


def update_note(
    client: Client,
    note_id: str,
    note: NoteUpdate,
    user_id: str
):
    data = jsonable_encoder(
        note,
        exclude_unset=True
    )

    if not data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Debe proporcionarse al menos un campo para actualizar"
        )

    try:
        response = (
            client
            .table("notes")
            .update(data)
            .eq("id", note_id)
            .eq("user_id", user_id)
            .select("*")
            .execute()
        )
    except APIError as error:
        _raise_database_error(error)

    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Note not found"
        )

    return response.data[0]


def delete_note(client: Client, note_id: str, user_id: str):
    try:
        response = (
            client
            .table("notes")
            .delete()
            .eq("id", note_id)
            .eq("user_id", user_id)
            .select("id")
            .execute()
        )
    except APIError as error:
        _raise_database_error(error)

    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Note not found"
        )

from fastapi import APIRouter, Depends, Response, status

from apps.backend.app.core.security import get_current_user
from apps.backend.app.schemas.note import (
    NoteCreate,
    NoteUpdate,
    NoteResponse,
)
from apps.backend.app.services.note_service import (
    create_note,
    delete_note,
    get_note_by_id,
    get_notes,
    update_note,
)

router = APIRouter()


@router.get(
    "/notes",
    tags=["Notes"],
    response_model=list[NoteResponse]
)
def read_notes(
    current_user=Depends(get_current_user)
):

    return get_notes(
        current_user["client"],
        current_user["id"]
    )


@router.get(
    "/notes/{note_id}",
    tags=["Notes"],
    response_model=NoteResponse
)
def read_note(
    note_id: str,
    current_user=Depends(get_current_user)
):

    return get_note_by_id(
        current_user["client"],
        note_id,
        current_user["id"]
    )


@router.post(
    "/notes",
    tags=["Notes"],
    response_model=NoteResponse,
    status_code=status.HTTP_201_CREATED
)
def add_note(
    note: NoteCreate,
    current_user=Depends(get_current_user)
):

    return create_note(
        current_user["client"],
        note,
        current_user["id"]
    )


@router.put(
    "/notes/{note_id}",
    tags=["Notes"],
    response_model=NoteResponse
)
def edit_note(
    note_id: str,
    note: NoteUpdate,
    current_user=Depends(get_current_user)
):

    return update_note(
        current_user["client"],
        note_id,
        note,
        current_user["id"]
    )


@router.delete(
    "/notes/{note_id}",
    tags=["Notes"],
    status_code=status.HTTP_204_NO_CONTENT
)
def remove_note(
    note_id: str,
    current_user=Depends(get_current_user)
):

    delete_note(
        current_user["client"],
        note_id,
        current_user["id"]
    )

    return Response(status_code=status.HTTP_204_NO_CONTENT)

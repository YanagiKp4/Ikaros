from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool

from apps.backend.app.core.security import get_current_user
from apps.backend.app.schemas.file import (
    FileLinkResponse,
    FileResponse,
    FileTextResponse,
    StorageUsageResponse,
)
from apps.backend.app.services.file_service import (
    MAX_FILE_BYTES,
    create_file_link,
    delete_file,
    get_file_text,
    get_files,
    get_storage_usage,
    store_file,
)


router = APIRouter(prefix="/files", tags=["Files"])


@router.get("", response_model=list[FileResponse])
def read_files(current_user=Depends(get_current_user)):
    return get_files(current_user["client"], current_user["id"])


@router.get("/usage", response_model=StorageUsageResponse)
def read_storage_usage(current_user=Depends(get_current_user)):
    return get_storage_usage(current_user["client"])


@asynccontextmanager
async def received_file(request: Request) -> AsyncIterator[Path]:
    """El cuerpo del pedido en un archivo temporal.

    Se lee por partes, después de comprobar la sesión, para no cargar en memoria
    el archivo ni aceptar uno sin límite.
    """
    with NamedTemporaryFile(delete_on_close=False) as temporary:
        size = 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > MAX_FILE_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                    detail="El archivo supera los 50 MB"
                )
            temporary.write(chunk)
        temporary.close()

        if size == 0:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="El archivo está vacío"
            )

        yield Path(temporary.name)


@router.post(
    "",
    response_model=FileResponse,
    status_code=status.HTTP_201_CREATED
)
async def add_file(
    request: Request,
    name: str = Query(min_length=1, max_length=255),
    current_user=Depends(get_current_user),
):
    """Recibe el contenido tal cual en el cuerpo, con su Content-Type."""
    async with received_file(request) as content:
        return await run_in_threadpool(
            store_file,
            current_user["client"],
            current_user["id"],
            content,
            name,
            request.headers.get("content-type"),
        )


@router.get("/{file_id}/text", response_model=FileTextResponse)
def read_file_text(file_id: UUID, current_user=Depends(get_current_user)):
    return get_file_text(current_user["client"], str(file_id), current_user["id"])


@router.get("/{file_id}/link", response_model=FileLinkResponse)
def read_file_link(
    file_id: UUID,
    download: bool = False,
    current_user=Depends(get_current_user),
):
    return create_file_link(
        current_user["client"], str(file_id), current_user["id"], download
    )


@router.delete("/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_file(file_id: UUID, current_user=Depends(get_current_user)):
    delete_file(current_user["client"], str(file_id), current_user["id"])

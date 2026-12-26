from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class FileResponse(BaseModel):
    id: str
    name: str
    mime_type: str
    size: int
    caption: str | None = None
    source: Literal["web", "telegram"]
    created_at: datetime
    text_status: Literal["pending", "ready", "empty", "failed", "unsupported"] = (
        "pending"
    )
    summary: str | None = None


class FileTextResponse(BaseModel):
    content: str


class FileLinkResponse(BaseModel):
    url: str


class StorageUsageResponse(BaseModel):
    used: int
    total: int

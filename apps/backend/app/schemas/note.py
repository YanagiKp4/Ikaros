from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator


class NoteUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(default="", max_length=100)

    content: str = Field(default="", max_length=20000)

    pinned: bool = False


class NoteCreate(NoteUpdate):
    @model_validator(mode="after")
    def require_text(self):
        if not (self.title + self.content).strip():
            raise ValueError("La nota necesita un título o un texto")

        return self


class NoteResponse(BaseModel):
    id: str
    user_id: str
    title: str
    content: str
    pinned: bool
    created_at: datetime
    updated_at: datetime

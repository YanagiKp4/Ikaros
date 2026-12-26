from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator

from apps.backend.app.schemas.reminder import ReminderRepeat


class AssistantRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=2000, pattern=r"\S")
    time_zone: str

    @field_validator("time_zone")
    @classmethod
    def validate_time_zone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (KeyError, OSError, ValueError) as error:
            raise ValueError("Zona horaria desconocida") from error
        return value


class AssistantMessageResponse(BaseModel):
    id: str
    role: str
    content: str
    can_undo: bool
    undone: bool
    created_at: datetime


# Argumentos de las herramientas. Los escribe el modelo, así que se validan
# igual que cualquier dato externo.


class ToolArguments(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


class NewTask(ToolArguments):
    title: str = Field(min_length=3)
    details: str | None = None
    due_date: date | None = None
    due_time: time | None = None


class NewReminder(ToolArguments):
    title: str = Field(min_length=3)
    date: date
    time: time
    repeat: ReminderRepeat | None = None


class NewNote(ToolArguments):
    title: str = ""
    content: str = Field(min_length=1)


class TaskNumber(ToolArguments):
    number: int

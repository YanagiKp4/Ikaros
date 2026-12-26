from datetime import date, datetime, time
from typing import Self
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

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


# Con valor por defecto, un campo `date` taparía al tipo `date`.
Day = date


class ToolArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class NewTask(ToolArguments):
    title: str = Field(min_length=3)
    details: str | None = None
    due_date: date | None = None
    due_time: time | None = None


class NewReminder(ToolArguments):
    title: str = Field(min_length=3)
    date: Day | None = None
    time: time
    day_of_month: int | None = Field(None, ge=1, le=31)
    repeat: ReminderRepeat | None = None
    # Tarea que ya existe, por su número en la lista de pendientes.
    number: int | None = None

    @model_validator(mode="after")
    def require_day(self) -> Self:
        if self.date is None and self.day_of_month is None:
            raise ValueError("Falta el día")
        return self


class MovedReminder(ToolArguments):
    number: int
    date: date
    time: time


class NewNote(ToolArguments):
    title: str = ""
    content: str = Field(min_length=1)


class TaskNumber(ToolArguments):
    number: int

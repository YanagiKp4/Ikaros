from datetime import date, datetime, time
from typing import Annotated, Literal
from unicodedata import combining, normalize
from zoneinfo import ZoneInfo

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
)

from apps.backend.app.schemas.reminder import ReminderRepeat


def _known_time_zone(value: str) -> str:
    try:
        ZoneInfo(value)
    except (KeyError, OSError, ValueError) as error:
        raise ValueError("Zona horaria desconocida") from error
    return value


TimeZoneName = Annotated[str, AfterValidator(_known_time_zone)]


class AssistantRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=2000, pattern=r"\S")
    time_zone: TimeZoneName


class PilotElement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    number: int = Field(ge=1, le=1000)
    kind: str = Field(max_length=20)
    name: str = Field(max_length=100)
    value: str = Field("", max_length=100)
    focused: bool = False


class PilotRequest(BaseModel):
    """Lo que el programa de Windows ve en la ventana activa. No se guarda."""

    model_config = ConfigDict(extra="forbid")

    request: str = Field(min_length=1, max_length=2000, pattern=r"\S")
    title: str = Field(max_length=150)
    program: str = Field(max_length=60)
    elements: list[PilotElement] = Field(max_length=150)
    history: list[Annotated[str, Field(max_length=200)]] = Field(max_length=20)


class PilotStep(BaseModel):
    action: Literal["click", "write", "press", "scroll", "open", "done"]
    number: int | None = None
    text: str = ""


class VoiceResponse(BaseModel):
    text: str


class AssistantMessageResponse(BaseModel):
    id: str
    role: str
    content: str
    can_undo: bool
    undone: bool
    created_at: datetime


# Argumentos de las herramientas. Los escribe el modelo, así que se validan
# igual que cualquier dato externo.


WEEKDAYS = (
    "lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo",
)


def _without_accents(text: str) -> str:
    return "".join(
        letter for letter in normalize("NFD", text) if not combining(letter)
    )


_SPOKEN_DAYS = {
    _without_accents(day): day
    for day in ("hoy", "mañana", "pasado mañana", *WEEKDAYS)
}


def _read_day(value) -> str | int | date | None:
    """Lee el día como lo dijo la persona. El programa calcula la fecha."""
    text = str(value or "").strip().lower()
    if text in ("", "sin día"):
        return None
    # El modelo a veces copia el día sin tilde, como lo escribió la persona.
    if spoken := _SPOKEN_DAYS.get(_without_accents(text)):
        return spoken
    if text.isdecimal() and 1 <= int(text) <= 31:
        return int(text)
    return date.fromisoformat(text)


# Un día relativo, un día del mes, una fecha, o nada si no lo dijo.
SpokenDay = Annotated[str | int | date | None, BeforeValidator(_read_day)]


class ToolArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class NewTask(ToolArguments):
    title: str = Field(min_length=3)
    details: str | None = None
    due_date: SpokenDay = None
    due_time: time | None = None


class NewReminder(ToolArguments):
    title: str = Field(min_length=3)
    day: SpokenDay = None
    time: time
    repeat: ReminderRepeat | None = None
    # Tarea que ya existe, por su número en la lista de pendientes.
    number: int | None = None


class FileDate(ToolArguments):
    title: str = Field(min_length=3)
    day: SpokenDay
    due_time: time | None = None


class MovedReminder(ToolArguments):
    number: int
    day: SpokenDay = None
    time: time


class NewNote(ToolArguments):
    title: str = ""
    content: str = Field(min_length=1)


class TaskNumber(ToolArguments):
    number: int


class SavedSearch(ToolArguments):
    words: str = Field(min_length=1)


class CalendarDays(ToolArguments):
    day: SpokenDay = None
    days: int = Field(1, ge=1, le=92)


class MailSearch(ToolArguments):
    words: str = ""
    sender: str = ""
    unread: bool = False
    days: int | None = Field(None, ge=1, le=3650)


class RecentItems(ToolArguments):
    kind: Literal["all", "note", "task", "file"] = "all"

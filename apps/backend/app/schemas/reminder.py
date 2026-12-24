from datetime import datetime
from enum import Enum
from typing import Self
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    field_validator,
    model_validator,
)


class ReminderStatus(str, Enum):
    pending = "pending"
    processing = "processing"
    sent = "sent"
    failed = "failed"
    cancelled = "cancelled"


class ReminderChannel(str, Enum):
    in_app = "in_app"
    email = "email"
    whatsapp = "whatsapp"
    push = "push"
    telegram = "telegram"


class ReminderRepeat(str, Enum):
    daily = "daily"
    weekly = "weekly"
    monthly = "monthly"


class RepeatFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    repeat: ReminderRepeat | None = None
    time_zone: str | None = None

    @field_validator("time_zone")
    @classmethod
    def validate_time_zone(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                ZoneInfo(value)
            except (KeyError, OSError, ValueError) as error:
                raise ValueError("Zona horaria desconocida") from error
        return value

    @model_validator(mode="after")
    def require_time_zone(self) -> Self:
        if self.repeat and not self.time_zone:
            raise ValueError("Un recordatorio que se repite necesita time_zone")
        return self


class ReminderCreate(RepeatFields):
    task_id: UUID
    remind_at: AwareDatetime
    channel: ReminderChannel = ReminderChannel.in_app


class TaskReminderCreate(RepeatFields):
    remind_at: AwareDatetime
    channel: ReminderChannel = ReminderChannel.in_app


class ReminderUpdate(RepeatFields):
    remind_at: AwareDatetime = None
    channel: ReminderChannel = None


class ReminderResponse(BaseModel):
    id: UUID
    task_id: UUID
    user_id: UUID
    remind_at: datetime
    status: ReminderStatus
    channel: ReminderChannel
    repeat: ReminderRepeat | None = None
    created_at: datetime
    updated_at: datetime

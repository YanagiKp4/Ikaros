from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from fastapi.encoders import jsonable_encoder
from postgrest import APIError
from supabase import Client

from apps.backend.app.schemas.reminder import (
    ReminderChannel,
    ReminderCreate,
    ReminderStatus,
    ReminderUpdate,
    TaskReminderCreate,
)
from apps.backend.app.services.telegram_service import get_telegram_status


PUBLIC_REMINDER_COLUMNS = (
    "id, task_id, user_id, remind_at, status, channel, repeat, time_zone, "
    "created_at, updated_at"
)


def _raise_database_error(error: APIError):
    if error.code == "42501":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permisos para acceder a este recordatorio"
        ) from error

    if error.code in {"22P02", "23514"}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Los datos del recordatorio no son válidos"
        ) from error

    if error.code == "23505":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="El recordatorio ya existe"
        ) from error

    raise HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail="Error al acceder al servicio de recordatorios"
    ) from error


def get_reminders(client: Client, user_id: str):
    try:
        response = (
            client
            .table("reminders")
            .select(PUBLIC_REMINDER_COLUMNS)
            .eq("user_id", user_id)
            .execute()
        )
    except APIError as error:
        _raise_database_error(error)

    return response.data


def get_reminder_by_id(
    client: Client,
    reminder_id: str,
    user_id: str
):
    try:
        response = (
            client
            .table("reminders")
            .select(PUBLIC_REMINDER_COLUMNS)
            .eq("id", reminder_id)
            .eq("user_id", user_id)
            .execute()
        )
    except APIError as error:
        _raise_database_error(error)

    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Recordatorio no encontrado"
        )

    return response.data[0]


def _validate_task_ownership(client: Client, task_id: str, user_id: str):
    try:
        response = (
            client
            .table("tasks")
            .select("id")
            .eq("id", task_id)
            .eq("user_id", user_id)
            .execute()
        )
    except APIError as error:
        _raise_database_error(error)

    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Task not found"
        )


def _validate_channel(client: Client, channel: str | None, user_id: str):
    if channel != ReminderChannel.telegram.value:
        return

    if not get_telegram_status(client, user_id)["linked"]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Vincula tu cuenta de Telegram antes de usar este canal"
        )


def _set_repeat_fields(data: dict, remind_at: str):
    """Completa los campos que dependen de la hora y de la repetición."""
    if data.get("repeat") is None:
        data.update(repeat=None, time_zone=None, repeat_day=None)
        return

    local = datetime.fromisoformat(remind_at).astimezone(
        ZoneInfo(data["time_zone"])
    )
    data["repeat_day"] = local.day


def create_reminder(
    client: Client,
    reminder: ReminderCreate,
    user_id: str
):
    data = jsonable_encoder(reminder)
    _validate_task_ownership(client, data["task_id"], user_id)
    _validate_channel(client, data["channel"], user_id)
    data["user_id"] = user_id
    data["status"] = ReminderStatus.pending.value
    _set_repeat_fields(data, data["remind_at"])

    try:
        response = (
            client
            .table("reminders")
            .insert(data)
            .select(PUBLIC_REMINDER_COLUMNS)
            .execute()
        )
    except APIError as error:
        _raise_database_error(error)

    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Supabase no devolvió el recordatorio creado"
        )

    return response.data[0]


def create_reminder_for_task(
    client: Client,
    task_id: str,
    reminder: TaskReminderCreate,
    user_id: str
):
    _validate_task_ownership(client, task_id, user_id)

    data = jsonable_encoder(reminder)
    _validate_channel(client, data["channel"], user_id)
    data["task_id"] = task_id
    data["user_id"] = user_id
    data["status"] = ReminderStatus.pending.value
    _set_repeat_fields(data, data["remind_at"])

    try:
        response = (
            client
            .table("reminders")
            .insert(data)
            .select(PUBLIC_REMINDER_COLUMNS)
            .execute()
        )
    except APIError as error:
        _raise_database_error(error)

    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Supabase no devolvió el recordatorio creado"
        )

    return response.data[0]


def update_reminder(
    client: Client,
    reminder_id: str,
    reminder: ReminderUpdate,
    user_id: str
):
    data = jsonable_encoder(
        reminder,
        exclude_unset=True
    )

    if not data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Debe proporcionarse al menos un campo para actualizar"
        )

    _validate_channel(client, data.get("channel"), user_id)

    if data.keys() & {"remind_at", "repeat", "time_zone"}:
        current = get_reminder_by_id(client, reminder_id, user_id)
        for field in ("repeat", "time_zone"):
            data.setdefault(field, current.get(field))
        _set_repeat_fields(data, data.get("remind_at", current["remind_at"]))

    try:
        response = (
            client
            .table("reminders")
            .update(data)
            .eq("id", reminder_id)
            .eq("user_id", user_id)
            .eq("status", ReminderStatus.pending.value)
            .select(PUBLIC_REMINDER_COLUMNS)
            .execute()
        )
    except APIError as error:
        _raise_database_error(error)

    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Recordatorio no encontrado"
        )

    return response.data[0]


def cancel_reminder(client: Client, reminder_id: str, user_id: str):
    payload = {
        "status": ReminderStatus.cancelled.value,
        "lease_expires_at": None,
    }

    try:
        response = (
            client
            .table("reminders")
            .update(payload)
            .eq("id", reminder_id)
            .eq("user_id", user_id)
            .eq("status", ReminderStatus.pending.value)
            .select(PUBLIC_REMINDER_COLUMNS)
            .execute()
        )
    except APIError as error:
        _raise_database_error(error)

    if len(response.data) == 1:
        return response.data[0]

    try:
        response = (
            client
            .table("reminders")
            .update(payload)
            .eq("id", reminder_id)
            .eq("user_id", user_id)
            .eq("status", ReminderStatus.processing.value)
            .is_("delivery_started_at", "null")
            .select(PUBLIC_REMINDER_COLUMNS)
            .execute()
        )
    except APIError as error:
        _raise_database_error(error)

    if len(response.data) == 1:
        return response.data[0]

    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="El recordatorio ya inició la entrega o no puede cancelarse",
    )


def delete_reminder(client: Client, reminder_id: str, user_id: str):
    try:
        response = (
            client
            .table("reminders")
            .delete()
            .eq("id", reminder_id)
            .eq("user_id", user_id)
            .select("id")
            .execute()
        )
    except APIError as error:
        _raise_database_error(error)

    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Recordatorio no encontrado"
        )

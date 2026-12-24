from calendar import monthrange
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo


def next_occurrence(
    remind_at: datetime,
    repeat: str,
    time_zone: str,
    repeat_day: int,
    after: datetime,
) -> datetime:
    """Primer aviso posterior a `after`, a la misma hora local.

    Los avisos perdidos, por ejemplo durante una caída, no se acumulan.
    """
    local = remind_at.astimezone(ZoneInfo(time_zone))

    while local <= after:
        if repeat == "monthly":
            year = local.year + local.month // 12
            month = local.month % 12 + 1
            day = min(repeat_day, monthrange(year, month)[1])
            local = local.replace(year=year, month=month, day=day)
        else:
            local += timedelta(days=7 if repeat == "weekly" else 1)

    return local.astimezone(timezone.utc)

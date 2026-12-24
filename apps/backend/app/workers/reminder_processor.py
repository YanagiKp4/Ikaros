import logging
import random
from datetime import datetime, timedelta, timezone
from dataclasses import dataclass
from threading import Event, Thread
from enum import Enum
from typing import Protocol
from uuid import uuid4

from postgrest import APIError
from supabase import Client, create_client

from apps.backend.app.core.config import (
    REMINDER_MAX_RETRIES,
    REMINDER_RETRY_BASE_DELAY_SECONDS,
    REMINDER_RETRY_JITTER_RATIO,
    REMINDER_RETRY_MAX_DELAY_SECONDS,
    SUPABASE_URL,
    SUPABASE_WORKER_KEY,
)
from apps.backend.app.services.recurrence import next_occurrence


logger = logging.getLogger(__name__)

REMINDER_LEASE_DURATION_SECONDS = 5 * 60
REMINDER_LEASE_RENEW_INTERVAL_SECONDS = 60


class DeliveryOutcome(str, Enum):
    unknown = "unknown"
    confirmed = "confirmed"
    failed = "failed"


class DeliveryFailureClass(str, Enum):
    retryable = "retryable"
    permanent = "permanent"


@dataclass(frozen=True)
class DeliveryResult:
    outcome: DeliveryOutcome
    failure_class: DeliveryFailureClass | None = None
    error_code: str | None = None

    def __post_init__(self):
        if (
            self.outcome == DeliveryOutcome.failed
            and self.failure_class is None
        ):
            raise ValueError(
                "A failed delivery result requires a failure_class"
            )

    @classmethod
    def confirmed_result(cls):
        return cls(outcome=DeliveryOutcome.confirmed)

    @classmethod
    def failed_result(
        cls,
        failure_class: DeliveryFailureClass,
        error_code: str | None = None,
    ):
        return cls(
            outcome=DeliveryOutcome.failed,
            failure_class=failure_class,
            error_code=error_code,
        )

    @classmethod
    def unknown_result(cls, error_code: str | None = None):
        return cls(
            outcome=DeliveryOutcome.unknown,
            error_code=error_code,
        )


class DeliveryError(Exception):
    def __init__(self, message: str = "", error_code: str | None = None):
        super().__init__(message)
        self.error_code = error_code


class RetryableDeliveryError(DeliveryError):
    pass


class PermanentDeliveryError(DeliveryError):
    pass


class UnknownDeliveryResultError(DeliveryError):
    pass


def calculate_retry_delay(retry_count: int) -> float:
    nominal_delay = min(
        REMINDER_RETRY_MAX_DELAY_SECONDS,
        REMINDER_RETRY_BASE_DELAY_SECONDS * (2 ** retry_count),
    )
    lower_bound = max(
        0.0,
        nominal_delay * (1 - REMINDER_RETRY_JITTER_RATIO),
    )
    upper_bound = min(
        float(REMINDER_RETRY_MAX_DELAY_SECONDS),
        nominal_delay * (1 + REMINDER_RETRY_JITTER_RATIO),
    )
    return random.uniform(lower_bound, upper_bound)


class ReminderDelivery(Protocol):
    def deliver(
        self,
        reminder: dict,
        idempotency_key: str,
    ) -> DeliveryResult:
        ...


class SimulatedDelivery:
    def deliver(
        self,
        reminder: dict,
        idempotency_key: str,
    ) -> DeliveryResult:
        logger.info(
            "Simulating reminder delivery reminder_id=%s task_id=%s channel=%s "
            "idempotency_key=%s",
            reminder["id"],
            reminder["task_id"],
            reminder["channel"],
            idempotency_key,
        )
        return DeliveryResult.confirmed_result()


def create_worker_client() -> Client:
    if not SUPABASE_WORKER_KEY:
        raise RuntimeError(
            "SUPABASE_WORKER_KEY is required to run the reminder worker"
        )

    return create_client(
        SUPABASE_URL,
        SUPABASE_WORKER_KEY
    )


class ReminderProcessor:
    def __init__(
        self,
        client: Client,
        batch_size: int,
        delivery: ReminderDelivery | None = None,
    ):
        if batch_size <= 0:
            raise ValueError("Reminder worker batch size must be positive")

        self.client = client
        self.batch_size = batch_size
        self.delivery = delivery or SimulatedDelivery()

    @staticmethod
    def lease_expiry(now: datetime) -> str:
        return (
            now + timedelta(seconds=REMINDER_LEASE_DURATION_SECONDS)
        ).isoformat()

    def get_due_reminders(self, now: datetime):
        response = (
            self.client
            .table("reminders")
            .select("id, task_id, remind_at, status, channel")
            .eq("status", "pending")
            .lte("remind_at", now.isoformat())
            .order("remind_at")
            .limit(self.batch_size)
            .execute()
        )

        return response.data

    def cancel_completed_tasks(self, now: datetime):
        """No avisa de una tarea que ya se completó."""
        for reminder in self.get_due_reminders(now):
            completed = (
                self.client
                .table("tasks")
                .select("id")
                .eq("id", reminder["task_id"])
                .eq("status", "completed")
                .execute()
                .data
            )
            if completed:
                (
                    self.client
                    .table("reminders")
                    .update({"status": "cancelled"})
                    .eq("id", reminder["id"])
                    .eq("status", "pending")
                    .execute()
                )

    def schedule_repeats(self, now: datetime):
        """Crea el siguiente aviso de cada recordatorio repetido que venció.

        No depende de la entrega: si un aviso falla, la serie continúa.
        """
        reminders = (
            self.client
            .table("reminders")
            .select(
                "id, task_id, user_id, remind_at, channel, repeat, "
                "time_zone, repeat_day"
            )
            .not_.is_("repeat", "null")
            .neq("status", "cancelled")
            .lte("remind_at", now.isoformat())
            .order("remind_at")
            .limit(self.batch_size)
            .execute()
            .data
        )

        for reminder in reminders:
            try:
                self._schedule_next(reminder, now)
            except Exception:
                logger.exception(
                    "Failed to schedule the next reminder reminder_id=%s",
                    reminder["id"],
                )

    def _schedule_next(self, reminder: dict, now: datetime):
        repeat_fields = {
            field: reminder[field]
            for field in ("repeat", "time_zone", "repeat_day")
        }
        slot = {
            "task_id": reminder["task_id"],
            "channel": reminder["channel"],
            "remind_at": next_occurrence(
                datetime.fromisoformat(reminder["remind_at"]),
                after=now,
                **repeat_fields,
            ).isoformat(),
        }

        try:
            (
                self.client
                .table("reminders")
                .insert({
                    **slot,
                    **repeat_fields,
                    "user_id": reminder["user_id"],
                    "status": "pending",
                })
                .execute()
            )
        except APIError as error:
            if error.code != "23505":
                raise
            # Ya hay un aviso a esa hora: la serie continúa en él.
            (
                self.client
                .table("reminders")
                .update(repeat_fields)
                .eq("task_id", slot["task_id"])
                .eq("channel", slot["channel"])
                .eq("remind_at", slot["remind_at"])
                .eq("status", "pending")
                .execute()
            )

        # Va al final: si el proceso se corta antes, el próximo ciclo repite
        # estos pasos y la restricción única evita el duplicado.
        (
            self.client
            .table("reminders")
            .update({"repeat": None})
            .eq("id", reminder["id"])
            .execute()
        )

    def claim_reminder(self, reminder_id: str, now: datetime) -> str | None:
        claim_token = str(uuid4())
        response = (
            self.client
            .table("reminders")
            .update({
                "status": "processing",
                "claim_token": claim_token,
                "lease_expires_at": self.lease_expiry(now),
            })
            .eq("id", reminder_id)
            .eq("status", "pending")
            .lte("remind_at", now.isoformat())
            .select("id, claim_token")
            .execute()
        )

        if not response.data:
            return None

        persisted_token = response.data[0].get("claim_token")
        if not persisted_token:
            raise RuntimeError(
                "Reminder claim did not return a claim_token "
                f"reminder_id={reminder_id}"
            )

        return str(persisted_token)

    def renew_lease(
        self,
        reminder_id: str,
        claim_token: str,
        now: datetime,
    ) -> bool:
        response = (
            self.client
            .table("reminders")
            .update({"lease_expires_at": self.lease_expiry(now)})
            .eq("id", reminder_id)
            .eq("status", "processing")
            .eq("claim_token", claim_token)
            .gt("lease_expires_at", now.isoformat())
            .select("id, lease_expires_at")
            .execute()
        )

        return bool(response.data)

    def transition_status(
        self,
        reminder_id: str,
        expected_status: str,
        new_status: str,
        expected_delivery_outcome: DeliveryOutcome | None = None,
        claim_token: str | None = None,
    ) -> bool:
        if not claim_token:
            raise ValueError("claim_token is required for status transitions")

        query = (
            self.client
            .table("reminders")
            .update({"status": new_status})
            .eq("id", reminder_id)
            .eq("status", expected_status)
            .eq("claim_token", claim_token)
        )
        if expected_delivery_outcome is not None:
            query = query.eq(
                "delivery_outcome",
                expected_delivery_outcome.value,
            )
        response = query.select("id").execute()

        return bool(response.data)

    def persist_delivery_outcome(
        self,
        reminder_id: str,
        claim_token: str,
        outcome: DeliveryOutcome,
        result_at: datetime,
        retry_metadata: dict | None = None,
    ) -> bool:
        payload = {
            "delivery_outcome": outcome.value,
            "delivery_result_at": result_at.isoformat(),
        }
        if retry_metadata is not None:
            payload.update(retry_metadata)

        response = (
            self.client
            .table("reminders")
            .update(payload)
            .eq("id", reminder_id)
            .eq("status", "processing")
            .eq("claim_token", claim_token)
            .select("id")
            .execute()
        )

        if len(response.data) != 1:
            raise RuntimeError(
                "Reminder delivery outcome was not persisted "
                f"reminder_id={reminder_id}"
            )

        return True

    def mark_delivery_started(
        self,
        reminder_id: str,
        claim_token: str,
        started_at: datetime,
    ) -> bool:
        response = (
            self.client
            .table("reminders")
            .update({"delivery_started_at": started_at.isoformat()})
            .eq("id", reminder_id)
            .eq("status", "processing")
            .eq("claim_token", claim_token)
            .is_("delivery_started_at", "null")
            .select("id")
            .execute()
        )

        return len(response.data) == 1

    def get_retryable_reminders(self, now: datetime):
        return (
            self.client
            .table("reminders")
            .select(
                "id, task_id, remind_at, status, channel, retry_count, "
                "next_retry_at, delivery_outcome, delivery_failure_class, "
                "delivery_error_code, claim_token"
            )
            .eq("status", "failed")
            .eq("delivery_outcome", DeliveryOutcome.failed.value)
            .eq("delivery_failure_class", DeliveryFailureClass.retryable.value)
            .lte("next_retry_at", now.isoformat())
            .lte("retry_count", REMINDER_MAX_RETRIES - 1)
            .limit(self.batch_size)
            .execute()
            .data
        )

    def claim_retry(self, reminder: dict, now: datetime) -> str | None:
        observed_claim_token = reminder.get("claim_token")
        if not observed_claim_token:
            return None

        retry_count = reminder.get("retry_count")
        if retry_count is None:
            return None

        claim_token = str(uuid4())

        response = (
            self.client
            .table("reminders")
            .update({
                "status": "processing",
                "claim_token": claim_token,
                "lease_expires_at": self.lease_expiry(now),
                "retry_count": retry_count + 1,
                "next_retry_at": None,
                "delivery_outcome": None,
                "delivery_result_at": None,
                "delivery_failure_class": None,
                "delivery_error_code": None,
                "terminal_reason": None,
            })
            .eq("id", reminder["id"])
            .eq("status", "failed")
            .eq("delivery_outcome", DeliveryOutcome.failed.value)
            .eq(
                "delivery_failure_class",
                DeliveryFailureClass.retryable.value,
            )
            .eq("retry_count", retry_count)
            .lte("next_retry_at", now.isoformat())
            .lte("retry_count", REMINDER_MAX_RETRIES - 1)
            .eq("claim_token", observed_claim_token)
            .select("id")
            .execute()
        )

        if not response.data:
            return None

        return claim_token

    def recover_expired_leases(self, now: datetime) -> int:
        reminders = (
            self.client
            .table("reminders")
            .select(
                "id, status, claim_token, delivery_outcome, "
                "delivery_started_at"
            )
            .eq("status", "processing")
            .lte("lease_expires_at", now.isoformat())
            .limit(self.batch_size)
            .execute()
            .data
        )
        recovered_count = 0

        for reminder in reminders:
            old_claim_token = reminder.get("claim_token")
            if not old_claim_token:
                continue

            new_claim_token = str(uuid4())
            outcome = reminder.get("delivery_outcome")
            delivery_started_at = reminder.get("delivery_started_at")
            if outcome is None and delivery_started_at is None:
                recovery_payload = {
                    "status": "pending",
                    "claim_token": None,
                    "lease_expires_at": None,
                }
            elif outcome is None:
                recovery_payload = {
                    "claim_token": new_claim_token,
                    "lease_expires_at": None,
                    "delivery_outcome": DeliveryOutcome.unknown.value,
                    "delivery_result_at": now.isoformat(),
                }
            else:
                recovery_payload = {
                    "claim_token": new_claim_token,
                    "lease_expires_at": (
                        None
                        if outcome == DeliveryOutcome.unknown.value
                        else self.lease_expiry(now)
                    ),
                }

            recovery_query = (
                self.client
                .table("reminders")
                .update(recovery_payload)
                .eq("id", reminder["id"])
                .eq("status", "processing")
                .eq("claim_token", old_claim_token)
                .lte("lease_expires_at", now.isoformat())
            )
            if outcome is None:
                recovery_query = recovery_query.is_(
                    "delivery_outcome",
                    "null",
                )
            if delivery_started_at is None:
                recovery_query = recovery_query.is_(
                    "delivery_started_at",
                    "null",
                )
            elif outcome is None:
                recovery_query = recovery_query.not_.is_(
                    "delivery_started_at",
                    "null",
                )
            response = (
                recovery_query
                .select("id, claim_token, lease_expires_at")
                .execute()
            )
            if len(response.data) == 1:
                recovered_count += 1

        return recovered_count

    def _retry_metadata(
        self,
        result: DeliveryResult,
        retry_count: int,
        result_at: datetime,
    ) -> dict:
        if result.failure_class is None:
            raise ValueError(
                "A failed delivery result requires a failure_class"
            )

        if result.failure_class != DeliveryFailureClass.retryable:
            return {
                "next_retry_at": None,
                "delivery_failure_class": (
                    result.failure_class.value
                    if result.failure_class is not None
                    else None
                ),
                "delivery_error_code": result.error_code,
                "terminal_reason": (
                    "permanent_failure"
                    if result.failure_class == DeliveryFailureClass.permanent
                    else None
                ),
            }

        if retry_count >= REMINDER_MAX_RETRIES:
            return {
                "next_retry_at": None,
                "delivery_failure_class": DeliveryFailureClass.retryable.value,
                "delivery_error_code": "max_retries_exceeded",
                "terminal_reason": "retry_exhausted",
            }

        delay = calculate_retry_delay(retry_count)
        return {
            "next_retry_at": (
                result_at + timedelta(seconds=delay)
            ).isoformat(),
            "delivery_failure_class": DeliveryFailureClass.retryable.value,
            "delivery_error_code": result.error_code,
            "terminal_reason": None,
        }

    def _complete_delivery_result(
        self,
        reminder_id: str,
        claim_token: str,
        result: DeliveryResult,
        retry_count: int,
        is_retry: bool = False,
    ) -> bool:
        if (
            result.outcome == DeliveryOutcome.failed
            and result.failure_class is None
        ):
            logger.error(
                "Unclassified failed delivery outcome reminder_id=%s",
                reminder_id,
            )
            result = DeliveryResult.unknown_result(
                "unclassified_failure"
            )

        result_at = datetime.now(timezone.utc)

        if result.outcome == DeliveryOutcome.confirmed and is_retry:
            retry_metadata = {
                "next_retry_at": None,
                "delivery_failure_class": None,
                "delivery_error_code": None,
                "terminal_reason": None,
            }
        elif result.outcome == DeliveryOutcome.unknown and is_retry:
            retry_metadata = {
                "next_retry_at": None,
                "delivery_failure_class": None,
                "delivery_error_code": result.error_code,
                "terminal_reason": None,
            }
        elif (
            result.outcome == DeliveryOutcome.failed
            and result.failure_class is not None
        ):
            retry_metadata = self._retry_metadata(
                result,
                retry_count,
                result_at,
            )
        else:
            retry_metadata = None

        self.persist_delivery_outcome(
            reminder_id,
            claim_token,
            result.outcome,
            result_at,
            retry_metadata,
        )

        if result.outcome == DeliveryOutcome.unknown:
            logger.warning(
                "Reminder delivery outcome is unknown reminder_id=%s",
                reminder_id,
            )
            return False

        if result.outcome == DeliveryOutcome.failed:
            failed = self.transition_status(
                reminder_id,
                "processing",
                "failed",
                expected_delivery_outcome=DeliveryOutcome.failed,
                claim_token=claim_token,
            )
            if failed:
                logger.info(
                    "Reminder transitioned to failed reminder_id=%s",
                    reminder_id,
                )
            return False

        sent = self.complete_confirmed_delivery(reminder_id, claim_token)
        if sent:
            logger.info(
                "Reminder processed and transitioned to sent reminder_id=%s",
                reminder_id,
            )
        return sent

    def process_retries(self, now: datetime | None = None) -> int:
        current_time = now or datetime.now(timezone.utc)
        reminders = self.get_retryable_reminders(current_time)
        processed_count = 0

        for reminder in reminders:
            claim_token = self.claim_retry(reminder, current_time)
            if not claim_token:
                continue

            retry_count = reminder["retry_count"] + 1
            result = self._deliver_with_lease_heartbeat(
                reminder,
                claim_token,
            )

            if result is None:
                continue

            if self._complete_delivery_result(
                reminder["id"],
                claim_token,
                result,
                retry_count,
                is_retry=True,
            ):
                processed_count += 1

        return processed_count

    def _deliver_with_lease_heartbeat(
        self,
        reminder: dict,
        claim_token: str,
    ) -> DeliveryResult | None:
        stop_heartbeat = Event()
        lease_lost = Event()

        def heartbeat():
            while not stop_heartbeat.wait(
                REMINDER_LEASE_RENEW_INTERVAL_SECONDS
            ):
                try:
                    renewed = self.renew_lease(
                        reminder["id"],
                        claim_token,
                        datetime.now(timezone.utc),
                    )
                except Exception:
                    logger.exception(
                        "Failed to renew reminder lease reminder_id=%s",
                        reminder["id"],
                    )
                    lease_lost.set()
                    return

                if not renewed:
                    logger.warning(
                        "Reminder lease was lost reminder_id=%s",
                        reminder["id"],
                    )
                    lease_lost.set()
                    return

        heartbeat_thread = Thread(target=heartbeat, daemon=True)
        heartbeat_thread.start()
        try:
            if lease_lost.is_set():
                return None

            started = self.mark_delivery_started(
                reminder["id"],
                claim_token,
                datetime.now(timezone.utc),
            )
            if not started or lease_lost.is_set():
                logger.warning(
                    "Reminder delivery was not authorized reminder_id=%s",
                    reminder["id"],
                )
                return None

            try:
                raw_result = self.delivery.deliver(
                    reminder,
                    self.delivery_key(reminder),
                )
            except Exception as error:
                logger.exception(
                    "Delivery adapter raised an exception reminder_id=%s",
                    reminder["id"],
                )
                raw_result = error
            result = self.classify_delivery_result(raw_result)
            if lease_lost.is_set():
                logger.warning(
                    "Reminder delivery lost its lease reminder_id=%s",
                    reminder["id"],
                )
                return None
            return result
        finally:
            stop_heartbeat.set()
            heartbeat_thread.join(timeout=1)

    def complete_confirmed_delivery(
        self,
        reminder_id: str,
        claim_token: str,
    ) -> bool:
        return self.transition_status(
            reminder_id,
            "processing",
            "sent",
            expected_delivery_outcome=DeliveryOutcome.confirmed,
            claim_token=claim_token,
        )

    def reconcile_delivery_outcomes(self) -> int:
        reconciled_count = 0
        transitions = (
            (DeliveryOutcome.confirmed, "sent"),
            (DeliveryOutcome.failed, "failed"),
        )

        for outcome, new_status in transitions:
            response = (
                self.client
                .table("reminders")
                .select("id, claim_token")
                .eq("status", "processing")
                .eq("delivery_outcome", outcome.value)
                .limit(self.batch_size)
                .execute()
            )

            for reminder in response.data:
                reminder_id = reminder["id"]
                claim_token = reminder.get("claim_token")
                if not claim_token:
                    continue
                reconciled = self.transition_status(
                    reminder_id,
                    "processing",
                    new_status,
                    expected_delivery_outcome=outcome,
                    claim_token=claim_token,
                )
                if reconciled:
                    reconciled_count += 1

        return reconciled_count

    @staticmethod
    def delivery_key(reminder: dict) -> str:
        return str(reminder["id"])

    @staticmethod
    def _normalize_delivery_result(outcome) -> DeliveryResult:
        if isinstance(outcome, DeliveryResult):
            return outcome
        if outcome is True:
            return DeliveryResult.confirmed_result()
        if outcome is False:
            return DeliveryResult.unknown_result("unclassified_failure")
        if isinstance(outcome, DeliveryOutcome):
            return DeliveryResult(outcome=outcome)
        return DeliveryResult(outcome=DeliveryOutcome(outcome))

    def classify_delivery_result(self, outcome) -> DeliveryResult:
        if isinstance(outcome, RetryableDeliveryError):
            return DeliveryResult.failed_result(
                DeliveryFailureClass.retryable,
                outcome.error_code,
            )
        if isinstance(outcome, PermanentDeliveryError):
            return DeliveryResult.failed_result(
                DeliveryFailureClass.permanent,
                outcome.error_code,
            )
        if isinstance(outcome, UnknownDeliveryResultError):
            return DeliveryResult.unknown_result(outcome.error_code)
        if isinstance(outcome, Exception):
            return DeliveryResult.unknown_result()
        if outcome is False:
            return DeliveryResult.unknown_result("unclassified_failure")
        return self._normalize_delivery_result(outcome)

    def process_due_reminders(self, now: datetime | None = None) -> int:
        current_time = now or datetime.now(timezone.utc)

        try:
            reminders = self.get_due_reminders(current_time)
        except Exception:
            logger.exception("Failed to fetch due reminders")
            return 0

        logger.info("Due reminders found count=%s", len(reminders))
        processed_count = 0

        for reminder in reminders:
            reminder_id = reminder["id"]

            try:
                claimed = self.claim_reminder(reminder_id, current_time)
            except Exception:
                logger.exception(
                    "Failed to claim reminder reminder_id=%s",
                    reminder_id
                )
                continue

            if not claimed:
                logger.info(
                    "Reminder was claimed by another worker reminder_id=%s",
                    reminder_id
                )
                continue

            logger.info("Reminder claimed reminder_id=%s", reminder_id)

            delivery_result = self._deliver_with_lease_heartbeat(
                reminder,
                claimed,
            )

            if delivery_result is None:
                continue

            try:
                processed = self._complete_delivery_result(
                    reminder_id,
                    claimed,
                    delivery_result,
                    0,
                )
            except Exception:
                logger.exception(
                    "Failed to complete reminder delivery result "
                    "reminder_id=%s",
                    reminder_id,
                )
                raise
            if processed:
                processed_count += 1

        return processed_count

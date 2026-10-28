import logging
import random
from datetime import datetime, timedelta, timezone
from dataclasses import dataclass
from threading import Event, Thread
from enum import Enum
from typing import Protocol
from uuid import uuid4

from supabase import Client, create_client

from apps.backend.app.core.config import (
    REMINDER_MAX_RETRIES,
    REMINDER_RETRY_BASE_DELAY_SECONDS,
    REMINDER_RETRY_JITTER_RATIO,
    REMINDER_RETRY_MAX_DELAY_SECONDS,
    SUPABASE_URL,
    SUPABASE_WORKER_KEY,
)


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

    @classmethod
    def confirmed_result(cls):
        return cls(outcome=DeliveryOutcome.confirmed)

    @classmethod
    def failed_result(
        cls,
        failure_class: DeliveryFailureClass | None = None,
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

        if not response.data:
            raise RuntimeError(
                "Reminder delivery outcome was not persisted "
                f"reminder_id={reminder_id}"
            )

        return True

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
            .select("id, status, claim_token, delivery_outcome")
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
            lease_expires_at = (
                None
                if outcome in {None, DeliveryOutcome.unknown.value}
                else self.lease_expiry(now)
            )
            response = (
                self.client
                .table("reminders")
                .update({
                    "claim_token": new_claim_token,
                    "lease_expires_at": lease_expires_at,
                })
                .eq("id", reminder["id"])
                .eq("status", "processing")
                .eq("claim_token", old_claim_token)
                .lte("lease_expires_at", now.isoformat())
                .select("id, claim_token, lease_expires_at")
                .execute()
            )
            if response.data:
                recovered_count += 1

        return recovered_count

    def _retry_metadata(
        self,
        result: DeliveryResult,
        retry_count: int,
        result_at: datetime,
    ) -> dict:
        if result.failure_class != DeliveryFailureClass.retryable:
            return {
                "next_retry_at": None,
                "delivery_failure_class": (
                    result.failure_class.value
                    if result.failure_class is not None
                    else None
                ),
                "delivery_error_code": result.error_code,
            }

        if retry_count >= REMINDER_MAX_RETRIES:
            return {
                "next_retry_at": None,
                "delivery_failure_class": DeliveryFailureClass.permanent.value,
                "delivery_error_code": "max_retries_exceeded",
            }

        delay = calculate_retry_delay(retry_count)
        return {
            "next_retry_at": (
                result_at + timedelta(seconds=delay)
            ).isoformat(),
            "delivery_failure_class": DeliveryFailureClass.retryable.value,
            "delivery_error_code": result.error_code,
        }

    def _complete_delivery_result(
        self,
        reminder_id: str,
        claim_token: str,
        result: DeliveryResult,
        retry_count: int,
        is_retry: bool = False,
    ) -> bool:
        result_at = datetime.now(timezone.utc)

        if result.outcome == DeliveryOutcome.confirmed and is_retry:
            retry_metadata = {
                "next_retry_at": None,
                "delivery_failure_class": None,
                "delivery_error_code": None,
            }
        elif result.outcome == DeliveryOutcome.unknown and is_retry:
            retry_metadata = {
                "next_retry_at": None,
                "delivery_failure_class": None,
                "delivery_error_code": result.error_code,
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
            try:
                result = self._deliver_with_lease_heartbeat(
                    reminder,
                    claim_token,
                )
            except Exception:
                logger.exception(
                    "Retry processing failed reminder_id=%s",
                    reminder["id"],
                )
                result = DeliveryResult.unknown_result()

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
    ) -> DeliveryResult:
        stop_heartbeat = Event()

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
                    return

                if not renewed:
                    logger.warning(
                        "Reminder lease was lost reminder_id=%s",
                        reminder["id"],
                    )
                    return

        heartbeat_thread = Thread(target=heartbeat, daemon=True)
        heartbeat_thread.start()
        try:
            return self.process_reminder(reminder)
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
            return DeliveryResult.failed_result()
        if isinstance(outcome, DeliveryOutcome):
            return DeliveryResult(outcome=outcome)
        return DeliveryResult(outcome=DeliveryOutcome(outcome))

    def process_reminder(self, reminder: dict) -> DeliveryResult:
        try:
            result = self.delivery.deliver(
                reminder,
                self.delivery_key(reminder),
            )
        except RetryableDeliveryError as error:
            return DeliveryResult.failed_result(
                DeliveryFailureClass.retryable,
                error.error_code,
            )
        except PermanentDeliveryError as error:
            return DeliveryResult.failed_result(
                DeliveryFailureClass.permanent,
                error.error_code,
            )
        except UnknownDeliveryResultError as error:
            return DeliveryResult.unknown_result(error.error_code)
        except Exception:
            logger.exception(
                "Delivery adapter raised an unclassified exception "
                "reminder_id=%s",
                reminder["id"],
            )
            return DeliveryResult.unknown_result()

        return self._normalize_delivery_result(result)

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

            try:
                delivery_result = self._deliver_with_lease_heartbeat(
                    reminder,
                    claimed,
                )
            except Exception:
                logger.exception(
                    "Reminder processing failed reminder_id=%s",
                    reminder_id
                )
                delivery_result = DeliveryResult.unknown_result()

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

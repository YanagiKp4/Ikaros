from datetime import datetime, timezone
from threading import Event, current_thread
from unittest.mock import Mock

import pytest

from apps.backend.app.workers import reminder_processor, reminder_worker
from apps.backend.app.workers.reminder_processor import (
    DeliveryFailureClass,
    DeliveryOutcome,
    DeliveryResult,
    PermanentDeliveryError,
    ReminderProcessor,
    RetryableDeliveryError,
    UnknownDeliveryResultError,
    calculate_retry_delay,
)


NOW = datetime(2026, 10, 1, 21, 0, tzinfo=timezone.utc)
REMINDER_A_ID = "00000000-0000-0000-0000-000000000111"
REMINDER_B_ID = "00000000-0000-0000-0000-000000000222"
REMINDER_C_ID = "00000000-0000-0000-0000-000000000333"


def reminder_row(reminder_id, remind_at, status="pending"):
    return {
        "id": reminder_id,
        "task_id": "00000000-0000-0000-0000-000000000011",
        "user_id": "00000000-0000-0000-0000-000000000001",
        "remind_at": remind_at,
        "status": status,
        "channel": "in_app",
    }


def test_get_due_reminders_selects_pending_expired_batch(
    fake_supabase_client,
):
    fake_supabase_client.seed(
        "reminders",
        [
            reminder_row(REMINDER_A_ID, "2026-10-01T19:00:00+00:00"),
            reminder_row(REMINDER_B_ID, "2026-10-01T22:00:00+00:00"),
            reminder_row(REMINDER_C_ID, "2026-10-01T20:00:00+00:00", "sent"),
        ],
    )
    processor = ReminderProcessor(fake_supabase_client, batch_size=10)

    due = processor.get_due_reminders(NOW)

    assert [reminder["id"] for reminder in due] == [REMINDER_A_ID]
    operation = fake_supabase_client.operations[-1]
    assert operation["filters"] == [
        ("eq", "status", "pending"),
        ("lte", "remind_at", NOW.isoformat()),
    ]


def test_claim_reminder_updates_pending_to_processing(
    fake_supabase_client,
):
    fake_supabase_client.seed(
        "reminders",
        [reminder_row(REMINDER_A_ID, "2026-10-01T19:00:00+00:00")],
    )
    processor = ReminderProcessor(fake_supabase_client, batch_size=10)

    claimed = processor.claim_reminder(REMINDER_A_ID, NOW)

    assert claimed is not None
    assert fake_supabase_client.tables["reminders"][0]["status"] == "processing"
    assert fake_supabase_client.tables["reminders"][0]["claim_token"] == claimed
    assert fake_supabase_client.tables["reminders"][0]["lease_expires_at"] == (
        "2026-10-01T21:05:00+00:00"
    )
    operation = fake_supabase_client.operations[-1]
    assert operation["filters"] == [
        ("eq", "id", REMINDER_A_ID),
        ("eq", "status", "pending"),
        ("lte", "remind_at", NOW.isoformat()),
    ]


def test_claim_does_not_reclaim_non_pending_reminder(fake_supabase_client):
    fake_supabase_client.seed(
        "reminders",
        [reminder_row(REMINDER_A_ID, "2026-10-01T19:00:00+00:00", "sent")],
    )
    processor = ReminderProcessor(fake_supabase_client, batch_size=10)

    claimed = processor.claim_reminder(REMINDER_A_ID, NOW)

    assert claimed is None
    assert fake_supabase_client.tables["reminders"][0]["status"] == "sent"


def processing_reminder_row(**overrides):
    return {
        **reminder_row(
            REMINDER_A_ID,
            "2026-10-01T19:00:00+00:00",
            "processing",
        ),
        "claim_token": "current-claim",
        "delivery_started_at": None,
        **overrides,
    }


def test_delivery_start_is_atomic_and_marks_started(fake_supabase_client):
    fake_supabase_client.seed("reminders", [processing_reminder_row()])
    processor = ReminderProcessor(fake_supabase_client, batch_size=10)

    started = processor.mark_delivery_started(
        REMINDER_A_ID,
        "current-claim",
        NOW,
    )

    assert started is True
    assert fake_supabase_client.tables["reminders"][0][
        "delivery_started_at"
    ] == NOW.isoformat()
    assert ("eq", "status", "processing") in (
        fake_supabase_client.operations[-1]["filters"]
    )
    assert ("eq", "claim_token", "current-claim") in (
        fake_supabase_client.operations[-1]["filters"]
    )
    assert ("is", "delivery_started_at", "null") in (
        fake_supabase_client.operations[-1]["filters"]
    )


@pytest.mark.parametrize(
    "overrides",
    [
        {"claim_token": "other-claim"},
        {"status": "pending"},
        {"delivery_started_at": "2026-10-01T20:59:00+00:00"},
    ],
)
def test_delivery_start_rejects_invalid_state(
    fake_supabase_client,
    overrides,
):
    fake_supabase_client.seed("reminders", [processing_reminder_row(**overrides)])
    processor = ReminderProcessor(fake_supabase_client, batch_size=10)

    started = processor.mark_delivery_started(
        REMINDER_A_ID,
        "current-claim",
        NOW,
    )

    assert started is False
    assert all(
        row.get("delivery_started_at") != NOW.isoformat()
        for row in fake_supabase_client.tables["reminders"]
    )


def test_delivery_start_requires_exactly_one_row(fake_supabase_client):
    fake_supabase_client.seed(
        "reminders",
        [processing_reminder_row(), processing_reminder_row()],
    )
    processor = ReminderProcessor(fake_supabase_client, batch_size=10)

    started = processor.mark_delivery_started(
        REMINDER_A_ID,
        "current-claim",
        NOW,
    )

    assert started is False


def test_delivery_is_not_called_when_start_is_not_authorized(
    fake_supabase_client,
):
    fake_supabase_client.seed(
        "reminders",
        [reminder_row(REMINDER_A_ID, "2026-10-01T19:00:00+00:00")],
    )
    delivery = Mock()
    processor = ReminderProcessor(
        fake_supabase_client,
        batch_size=10,
        delivery=delivery,
    )
    processor.mark_delivery_started = Mock(return_value=False)

    assert processor.process_due_reminders(NOW) == 0
    delivery.deliver.assert_not_called()


def test_heartbeat_loss_before_start_blocks_delivery(
    fake_supabase_client,
    monkeypatch,
):
    fake_supabase_client.seed(
        "reminders",
        [reminder_row(REMINDER_A_ID, "2026-10-01T19:00:00+00:00")],
    )
    monkeypatch.setattr(
        reminder_processor,
        "REMINDER_LEASE_RENEW_INTERVAL_SECONDS",
        0.001,
    )
    renewal_attempted = Event()
    delivery = Mock()
    processor = ReminderProcessor(
        fake_supabase_client,
        batch_size=10,
        delivery=delivery,
    )

    heartbeat_threads = []

    def lose_lease(*args, **kwargs):
        heartbeat_threads.append(current_thread())
        renewal_attempted.set()
        return False

    def mark_after_renewal(*args, **kwargs):
        assert renewal_attempted.wait(timeout=1)
        # El hilo termina despues de registrar la perdida del lease.
        heartbeat_threads[0].join(timeout=1)
        return True

    processor.renew_lease = Mock(side_effect=lose_lease)
    processor.mark_delivery_started = Mock(side_effect=mark_after_renewal)

    assert processor.process_due_reminders(NOW) == 0
    delivery.deliver.assert_not_called()


def test_delivery_method_cannot_bypass_lifecycle(fake_supabase_client):
    processor = ReminderProcessor(fake_supabase_client, batch_size=10)

    assert not hasattr(processor, "process_reminder")


def test_heartbeat_loss_withholds_follow_up_updates(
    fake_supabase_client,
    monkeypatch,
):
    fake_supabase_client.seed(
        "reminders",
        [reminder_row(REMINDER_A_ID, "2026-10-01T19:00:00+00:00")],
    )
    monkeypatch.setattr(
        reminder_processor,
        "REMINDER_LEASE_RENEW_INTERVAL_SECONDS",
        0.001,
    )
    delivery_started = Event()
    release_delivery = Event()

    class SlowDelivery:
        def deliver(self, reminder, idempotency_key):
            delivery_started.set()
            release_delivery.wait(timeout=1)
            return DeliveryResult.confirmed_result()

    processor = ReminderProcessor(
        fake_supabase_client,
        batch_size=10,
        delivery=SlowDelivery(),
    )
    processor.renew_lease = Mock(return_value=False)

    result = processor.process_due_reminders(NOW)
    release_delivery.set()

    assert delivery_started.is_set()
    assert result == 0
    assert fake_supabase_client.tables["reminders"][0]["status"] == (
        "processing"
    )


def test_lease_renews_only_for_current_unexpired_claim(
    fake_supabase_client,
):
    fake_supabase_client.seed(
        "reminders",
        [
            {
                **reminder_row(
                    REMINDER_A_ID,
                    "2026-10-01T19:00:00+00:00",
                    "processing",
                ),
                "claim_token": "current-claim",
                "lease_expires_at": "2026-10-01T21:04:00+00:00",
            }
        ],
    )
    processor = ReminderProcessor(fake_supabase_client, batch_size=10)

    renewed = processor.renew_lease(REMINDER_A_ID, "current-claim", NOW)
    assert fake_supabase_client.tables["reminders"][0]["lease_expires_at"] == (
        "2026-10-01T21:05:00+00:00"
    )
    fake_supabase_client.tables["reminders"][0]["lease_expires_at"] = NOW.isoformat()
    expired = processor.renew_lease(REMINDER_A_ID, "current-claim", NOW)
    stale = processor.renew_lease(REMINDER_A_ID, "stale-claim", NOW)

    assert renewed is True
    assert expired is False
    assert stale is False


def test_expired_lease_recovery_requeues_delivery_that_never_started(
    fake_supabase_client,
):
    fake_supabase_client.seed(
        "reminders",
        [
            {
                **reminder_row(
                    REMINDER_A_ID,
                    "2026-10-01T19:00:00+00:00",
                    "processing",
                ),
                "claim_token": "old-claim",
                "lease_expires_at": "2026-10-01T20:00:00+00:00",
                "delivery_outcome": None,
                "delivery_started_at": None,
            }
        ],
    )
    delivery = Mock()
    processor = ReminderProcessor(
        fake_supabase_client,
        batch_size=10,
        delivery=delivery,
    )

    recovered = processor.recover_expired_leases(NOW)

    row = fake_supabase_client.tables["reminders"][0]
    assert recovered == 1
    assert row["claim_token"] != "old-claim"
    assert row["lease_expires_at"] is None
    assert row["status"] == "pending"
    assert row["claim_token"] is None
    assert row["delivery_outcome"] is None
    delivery.deliver.assert_not_called()

    with pytest.raises(RuntimeError, match="was not persisted"):
        processor.persist_delivery_outcome(
            REMINDER_A_ID,
            "old-claim",
            DeliveryOutcome.confirmed,
            NOW,
        )


def test_expired_lease_with_started_delivery_becomes_unknown(
    fake_supabase_client,
):
    fake_supabase_client.seed(
        "reminders",
        [
            {
                **reminder_row(
                    REMINDER_A_ID,
                    "2026-10-01T19:00:00+00:00",
                    "processing",
                ),
                "claim_token": "old-claim",
                "lease_expires_at": "2026-10-01T20:00:00+00:00",
                "delivery_outcome": None,
                "delivery_started_at": "2026-10-01T20:00:01+00:00",
            }
        ],
    )
    processor = ReminderProcessor(fake_supabase_client, batch_size=10)

    assert processor.recover_expired_leases(NOW) == 1
    row = fake_supabase_client.tables["reminders"][0]
    assert row["status"] == "processing"
    assert row["delivery_outcome"] == "unknown"
    assert row["delivery_result_at"] == NOW.isoformat()
    assert row["lease_expires_at"] is None
    assert row["claim_token"] != "old-claim"


def test_expired_confirmed_lease_is_reconciled_without_delivery(
    fake_supabase_client,
):
    fake_supabase_client.seed(
        "reminders",
        [
            {
                **reminder_row(
                    REMINDER_A_ID,
                    "2026-10-01T19:00:00+00:00",
                    "processing",
                ),
                "claim_token": "old-claim",
                "lease_expires_at": "2026-10-01T20:00:00+00:00",
                "delivery_outcome": "confirmed",
            }
        ],
    )
    delivery = Mock()
    processor = ReminderProcessor(
        fake_supabase_client,
        batch_size=10,
        delivery=delivery,
    )

    assert processor.recover_expired_leases(NOW) == 1
    assert processor.reconcile_delivery_outcomes() == 1
    assert fake_supabase_client.tables["reminders"][0]["status"] == "sent"
    delivery.deliver.assert_not_called()


def test_successful_processing_transitions_to_sent(fake_supabase_client):
    fake_supabase_client.seed(
        "reminders",
        [reminder_row(REMINDER_A_ID, "2026-10-01T19:00:00+00:00")],
    )
    processor = ReminderProcessor(fake_supabase_client, batch_size=10)

    processed = processor.process_due_reminders(NOW)

    assert processed == 1
    assert fake_supabase_client.tables["reminders"][0]["status"] == "sent"
    update_operations = [
        operation
        for operation in fake_supabase_client.operations
        if operation["operation"] == "update"
    ]
    claim_payload = update_operations[0]["payload"]
    outcome_payload = next(
        operation["payload"]
        for operation in update_operations
        if "delivery_outcome" in operation["payload"]
    )
    assert claim_payload["status"] == "processing"
    assert claim_payload["claim_token"]
    assert outcome_payload["delivery_outcome"] == "confirmed"
    assert outcome_payload["delivery_result_at"]
    assert ("eq", "claim_token", claim_payload["claim_token"]) in (
        update_operations[1]["filters"]
    )
    assert {"status": "sent"} in [
        operation["payload"] for operation in update_operations
    ]


def test_stale_claim_token_cannot_transition_processing_reminder(
    fake_supabase_client,
):
    fake_supabase_client.seed(
        "reminders",
        [
            {
                **reminder_row(
                    REMINDER_A_ID,
                    "2026-10-01T19:00:00+00:00",
                    "processing",
                ),
                "claim_token": "current-claim",
                "delivery_outcome": "confirmed",
            }
        ],
    )
    processor = ReminderProcessor(fake_supabase_client, batch_size=10)

    transitioned = processor.complete_confirmed_delivery(
        REMINDER_A_ID,
        "stale-claim",
    )

    assert transitioned is False
    assert fake_supabase_client.tables["reminders"][0]["status"] == (
        "processing"
    )


def test_stale_claim_token_cannot_persist_delivery_outcome(
    fake_supabase_client,
):
    fake_supabase_client.seed(
        "reminders",
        [
            {
                **reminder_row(
                    REMINDER_A_ID,
                    "2026-10-01T19:00:00+00:00",
                    "processing",
                ),
                "claim_token": "current-claim",
            }
        ],
    )
    processor = ReminderProcessor(fake_supabase_client, batch_size=10)

    with pytest.raises(RuntimeError, match="was not persisted"):
        processor.persist_delivery_outcome(
            REMINDER_A_ID,
            "stale-claim",
            DeliveryOutcome.confirmed,
            NOW,
        )

    assert "delivery_outcome" not in fake_supabase_client.tables["reminders"][0]


def test_persist_delivery_outcome_requires_exactly_one_row(
    fake_supabase_client,
):
    row = {
        **reminder_row(
            REMINDER_A_ID,
            "2026-10-01T19:00:00+00:00",
            "processing",
        ),
        "claim_token": "current-claim",
    }
    fake_supabase_client.seed("reminders", [row, dict(row)])
    processor = ReminderProcessor(fake_supabase_client, batch_size=10)

    with pytest.raises(RuntimeError, match="was not persisted"):
        processor.persist_delivery_outcome(
            REMINDER_A_ID,
            "current-claim",
            DeliveryOutcome.confirmed,
            NOW,
        )


def test_successful_delivery_is_required_before_sent(fake_supabase_client):
    fake_supabase_client.seed(
        "reminders",
        [reminder_row(REMINDER_A_ID, "2026-10-01T19:00:00+00:00")],
    )
    delivery = Mock()
    delivery.deliver.return_value = True
    processor = ReminderProcessor(
        fake_supabase_client,
        batch_size=10,
        delivery=delivery,
    )

    processed = processor.process_due_reminders(NOW)

    assert processed == 1
    delivery.deliver.assert_called_once_with(
        {
            "id": REMINDER_A_ID,
            "task_id": "00000000-0000-0000-0000-000000000011",
            "user_id": "00000000-0000-0000-0000-000000000001",
            "remind_at": "2026-10-01T19:00:00+00:00",
            "status": "pending",
            "channel": "in_app",
        },
        REMINDER_A_ID,
    )
    assert fake_supabase_client.tables["reminders"][0]["status"] == "sent"


@pytest.mark.parametrize(
    ("result", "expected_class"),
    [
        (
            DeliveryResult.failed_result(DeliveryFailureClass.retryable),
            DeliveryFailureClass.retryable,
        ),
        (
            DeliveryResult.failed_result(DeliveryFailureClass.permanent),
            DeliveryFailureClass.permanent,
        ),
    ],
)
def test_delivery_result_preserves_failure_class(
    fake_supabase_client,
    result,
    expected_class,
):
    delivery = Mock()
    delivery.deliver.return_value = result
    processor = ReminderProcessor(
        fake_supabase_client,
        batch_size=10,
        delivery=delivery,
    )

    processed = processor.classify_delivery_result(result)

    assert processed.outcome == DeliveryOutcome.failed
    assert processed.failure_class == expected_class


def test_delivery_result_preserves_optional_error_code(fake_supabase_client):
    delivery = Mock()
    delivery.deliver.return_value = DeliveryResult.failed_result(
        DeliveryFailureClass.retryable,
        error_code="temporary_unavailable",
    )
    processor = ReminderProcessor(
        fake_supabase_client,
        batch_size=10,
        delivery=delivery,
    )

    result = processor.classify_delivery_result(
        DeliveryResult.failed_result(
            DeliveryFailureClass.retryable,
            error_code="temporary_unavailable",
        )
    )

    assert result.error_code == "temporary_unavailable"


@pytest.mark.parametrize(
    ("error", "expected_outcome", "expected_class", "error_code"),
    [
        (
            RetryableDeliveryError("temporary", "temporary_error"),
            DeliveryOutcome.failed,
            DeliveryFailureClass.retryable,
            "temporary_error",
        ),
        (
            PermanentDeliveryError("permanent", "invalid_request"),
            DeliveryOutcome.failed,
            DeliveryFailureClass.permanent,
            "invalid_request",
        ),
        (
            UnknownDeliveryResultError("ambiguous", "ambiguous_result"),
            DeliveryOutcome.unknown,
            None,
            "ambiguous_result",
        ),
    ],
)
def test_typed_delivery_errors_are_classified(
    fake_supabase_client,
    error,
    expected_outcome,
    expected_class,
    error_code,
):
    processor = ReminderProcessor(
        fake_supabase_client,
        batch_size=10,
    )

    result = processor.classify_delivery_result(error)

    assert result.outcome == expected_outcome
    assert result.failure_class == expected_class
    assert result.error_code == error_code


def test_generic_delivery_exception_becomes_unknown(fake_supabase_client):
    processor = ReminderProcessor(
        fake_supabase_client,
        batch_size=10,
    )

    result = processor.classify_delivery_result(RuntimeError("unclassified"))

    assert result == DeliveryResult.unknown_result()


def test_simulated_delivery_confirms(fake_supabase_client):
    processor = ReminderProcessor(fake_supabase_client, batch_size=10)

    result = processor.classify_delivery_result(
        DeliveryResult.confirmed_result()
    )

    assert result == DeliveryResult.confirmed_result()


def test_failed_delivery_transitions_to_failed_without_sent(
    fake_supabase_client,
):
    fake_supabase_client.seed(
        "reminders",
        [reminder_row(REMINDER_A_ID, "2026-10-01T19:00:00+00:00")],
    )
    delivery = Mock()
    delivery.deliver.return_value = DeliveryResult.failed_result(
        DeliveryFailureClass.retryable,
        "temporary_error",
    )
    processor = ReminderProcessor(
        fake_supabase_client,
        batch_size=10,
        delivery=delivery,
    )

    processed = processor.process_due_reminders(NOW)

    assert processed == 0
    delivery.deliver.assert_called_once()
    assert fake_supabase_client.tables["reminders"][0]["status"] == "failed"
    update_payloads = [
        operation["payload"]
        for operation in fake_supabase_client.operations
        if operation["operation"] == "update"
    ]
    assert update_payloads[0]["status"] == "processing"
    assert update_payloads[0]["claim_token"]
    outcome_payload = next(
        payload for payload in update_payloads
        if payload.get("delivery_outcome") == "failed"
    )
    assert outcome_payload["delivery_result_at"]
    update_operations = [
        operation
        for operation in fake_supabase_client.operations
        if operation["operation"] == "update"
    ]
    assert ("eq", "claim_token", update_payloads[0]["claim_token"]) in next(
        operation["filters"]
        for operation in update_operations
        if operation["payload"].get("delivery_outcome") == "failed"
    )
    assert {"status": "failed"} in update_payloads


def test_unclassified_failed_delivery_becomes_unknown(
    fake_supabase_client,
):
    fake_supabase_client.seed(
        "reminders",
        [reminder_row(REMINDER_A_ID, "2026-10-01T19:00:00+00:00")],
    )
    processor = ReminderProcessor(fake_supabase_client, batch_size=10)

    result = processor.classify_delivery_result(False)

    assert result.outcome == DeliveryOutcome.unknown
    assert result.error_code == "unclassified_failure"


def test_delivery_happens_before_sent_transition(fake_supabase_client):
    fake_supabase_client.seed(
        "reminders",
        [reminder_row(REMINDER_A_ID, "2026-10-01T19:00:00+00:00")],
    )
    events = []

    class RecordingDelivery:
        def deliver(self, reminder, idempotency_key):
            events.append(("delivery", idempotency_key))
            return DeliveryOutcome.confirmed

    processor = ReminderProcessor(
        fake_supabase_client,
        batch_size=10,
        delivery=RecordingDelivery(),
    )
    original_transition = processor.transition_status

    def record_transition(
        reminder_id,
        expected_status,
        new_status,
        expected_delivery_outcome=None,
        claim_token=None,
    ):
        if new_status == "sent":
            events.append("sent")
        return original_transition(
            reminder_id,
            expected_status,
            new_status,
            expected_delivery_outcome,
            claim_token,
        )

    processor.transition_status = record_transition

    processor.process_due_reminders(NOW)

    assert events == [("delivery", REMINDER_A_ID), "sent"]


def test_delivery_exception_persists_unknown_and_stays_processing(
    fake_supabase_client,
):
    fake_supabase_client.seed(
        "reminders",
        [reminder_row(REMINDER_A_ID, "2026-10-01T19:00:00+00:00")],
    )
    delivery = Mock()
    delivery.deliver.side_effect = RuntimeError("simulated delivery failure")
    processor = ReminderProcessor(
        fake_supabase_client,
        batch_size=10,
        delivery=delivery,
    )

    processed = processor.process_due_reminders(NOW)

    assert processed == 0
    assert fake_supabase_client.tables["reminders"][0]["status"] == "processing"
    update_payloads = [
        operation["payload"]
        for operation in fake_supabase_client.operations
        if operation["operation"] == "update"
    ]
    assert update_payloads[0]["status"] == "processing"
    assert update_payloads[0]["claim_token"]
    outcome_payload = next(
        payload for payload in update_payloads
        if payload.get("delivery_outcome") == "unknown"
    )
    assert "delivery_result_at" in outcome_payload
    update_operations = [
        operation
        for operation in fake_supabase_client.operations
        if operation["operation"] == "update"
    ]
    assert ("eq", "claim_token", update_payloads[0]["claim_token"]) in next(
        operation["filters"]
        for operation in update_operations
        if operation["payload"].get("delivery_outcome") == "unknown"
    )
    assert len(update_payloads) == 3


def test_processing_error_persists_unknown_and_stays_processing(
    fake_supabase_client,
):
    fake_supabase_client.seed(
        "reminders",
        [reminder_row(REMINDER_A_ID, "2026-10-01T19:00:00+00:00")],
    )
    delivery = Mock()
    delivery.deliver.side_effect = RuntimeError("simulated processing failure")
    processor = ReminderProcessor(
        fake_supabase_client,
        batch_size=10,
        delivery=delivery,
    )

    processed = processor.process_due_reminders(NOW)

    assert processed == 0
    assert fake_supabase_client.tables["reminders"][0]["status"] == "processing"
    assert (
        fake_supabase_client.tables["reminders"][0]["delivery_outcome"]
        == "unknown"
    )


def test_delivery_key_is_stable_for_repeated_logical_delivery(
    fake_supabase_client,
):
    processor = ReminderProcessor(
        fake_supabase_client,
        batch_size=10,
    )
    reminder = reminder_row(REMINDER_A_ID, "2026-10-01T19:00:00+00:00")

    assert [
        processor.delivery_key(reminder),
        processor.delivery_key(reminder),
    ] == [
        REMINDER_A_ID,
        REMINDER_A_ID,
    ]


def test_different_reminders_have_different_delivery_keys(
    fake_supabase_client,
):
    processor = ReminderProcessor(
        fake_supabase_client,
        batch_size=10,
    )

    assert [
        processor.delivery_key(
            reminder_row(REMINDER_A_ID, "2026-10-01T19:00:00+00:00")
        ),
        processor.delivery_key(
            reminder_row(REMINDER_B_ID, "2026-10-01T19:00:00+00:00")
        ),
    ] == [
        REMINDER_A_ID,
        REMINDER_B_ID,
    ]


def test_unknown_delivery_persists_unknown_and_does_not_send(
    fake_supabase_client,
):
    fake_supabase_client.seed(
        "reminders",
        [reminder_row(REMINDER_A_ID, "2026-10-01T19:00:00+00:00")],
    )
    delivery = Mock()
    delivery.deliver.return_value = DeliveryOutcome.unknown
    processor = ReminderProcessor(
        fake_supabase_client,
        batch_size=10,
        delivery=delivery,
    )

    processed = processor.process_due_reminders(NOW)

    row = fake_supabase_client.tables["reminders"][0]
    assert processed == 0
    assert row["status"] == "processing"
    assert row["delivery_outcome"] == "unknown"
    assert row["delivery_result_at"]


def test_confirmed_delivery_can_complete_sent_without_delivery(
    fake_supabase_client,
):
    fake_supabase_client.seed(
        "reminders",
        [
            {
                **reminder_row(
                    REMINDER_A_ID,
                    "2026-10-01T19:00:00+00:00",
                    "processing",
                ),
                "claim_token": "claim-confirmed",
                "delivery_outcome": "confirmed",
                "delivery_result_at": "2026-10-01T21:01:00+00:00",
            }
        ],
    )
    delivery = Mock()
    processor = ReminderProcessor(
        fake_supabase_client,
        batch_size=10,
        delivery=delivery,
    )

    completed = processor.complete_confirmed_delivery(
        REMINDER_A_ID,
        "claim-confirmed",
    )

    assert completed is True
    assert fake_supabase_client.tables["reminders"][0]["status"] == "sent"
    delivery.deliver.assert_not_called()


def test_sent_requires_confirmed_delivery_outcome(fake_supabase_client):
    fake_supabase_client.seed(
        "reminders",
        [
            {
                **reminder_row(
                    REMINDER_A_ID,
                    "2026-10-01T19:00:00+00:00",
                    "processing",
                ),
                "claim_token": "claim-unknown",
                "delivery_outcome": "unknown",
            }
        ],
    )
    processor = ReminderProcessor(fake_supabase_client, batch_size=10)

    completed = processor.complete_confirmed_delivery(
        REMINDER_A_ID,
        "claim-unknown",
    )

    assert completed is False
    assert fake_supabase_client.tables["reminders"][0]["status"] == "processing"


def test_crash_before_result_persistence_does_not_mark_sent(
    fake_supabase_client,
    monkeypatch,
):
    fake_supabase_client.seed(
        "reminders",
        [reminder_row(REMINDER_A_ID, "2026-10-01T19:00:00+00:00")],
    )
    processor = ReminderProcessor(fake_supabase_client, batch_size=10)
    monkeypatch.setattr(
        processor,
        "persist_delivery_outcome",
        Mock(side_effect=RuntimeError("simulated crash")),
    )

    with pytest.raises(RuntimeError, match="simulated crash"):
        processor.process_due_reminders(NOW)

    row = fake_supabase_client.tables["reminders"][0]
    assert row["status"] == "processing"
    assert "delivery_outcome" not in row


def test_result_persistence_failure_is_not_hidden(fake_supabase_client):
    fake_supabase_client.seed(
        "reminders",
        [reminder_row(REMINDER_A_ID, "2026-10-01T19:00:00+00:00")],
    )
    fake_supabase_client.execute_errors = [
        None,
        None,
        RuntimeError("database down"),
    ]
    processor = ReminderProcessor(fake_supabase_client, batch_size=10)

    with pytest.raises(RuntimeError, match="database down"):
        processor.process_due_reminders(NOW)

    assert fake_supabase_client.tables["reminders"][0]["status"] == "processing"


def test_two_workers_cannot_claim_same_reminder(fake_supabase_client):
    fake_supabase_client.seed(
        "reminders",
        [reminder_row(REMINDER_A_ID, "2026-10-01T19:00:00+00:00")],
    )
    first_processor = ReminderProcessor(fake_supabase_client, batch_size=10)
    second_processor = ReminderProcessor(fake_supabase_client, batch_size=10)

    first_claim = first_processor.claim_reminder(REMINDER_A_ID, NOW)
    second_claim = second_processor.claim_reminder(REMINDER_A_ID, NOW)

    assert first_claim is not None
    assert second_claim is None


@pytest.mark.parametrize(
    ("outcome", "expected_status"),
    [
        ("confirmed", "sent"),
        ("failed", "failed"),
    ],
)
def test_reconcile_processing_delivery_outcome(
    fake_supabase_client,
    outcome,
    expected_status,
):
    fake_supabase_client.seed(
        "reminders",
        [
            {
                **reminder_row(
                    REMINDER_A_ID,
                    "2026-10-01T19:00:00+00:00",
                    "processing",
                ),
                "claim_token": "claim-confirmed",
                "delivery_outcome": outcome,
                "delivery_result_at": "2026-10-01T21:01:00+00:00",
            }
        ],
    )
    delivery = Mock()
    processor = ReminderProcessor(
        fake_supabase_client,
        batch_size=10,
        delivery=delivery,
    )

    reconciled = processor.reconcile_delivery_outcomes()

    row = fake_supabase_client.tables["reminders"][0]
    assert reconciled == 1
    assert row["status"] == expected_status
    assert row["delivery_outcome"] == outcome
    delivery.deliver.assert_not_called()


@pytest.mark.parametrize("outcome", [None, "unknown"])
def test_reconcile_leaves_uncertain_processing_reminders_unchanged(
    fake_supabase_client,
    outcome,
):
    row = reminder_row(
        REMINDER_A_ID,
        "2026-10-01T19:00:00+00:00",
        "processing",
    )
    if outcome is not None:
        row["delivery_outcome"] = outcome
    fake_supabase_client.seed("reminders", [row])
    processor = ReminderProcessor(fake_supabase_client, batch_size=10)

    reconciled = processor.reconcile_delivery_outcomes()

    assert reconciled == 0
    assert fake_supabase_client.tables["reminders"][0]["status"] == "processing"
    assert fake_supabase_client.tables["reminders"][0].get(
        "delivery_outcome"
    ) == outcome


@pytest.mark.parametrize("outcome", [None, "unknown"])
def test_uncertain_processing_reminder_is_not_delivered_again(
    fake_supabase_client,
    outcome,
):
    row = reminder_row(
        REMINDER_A_ID,
        "2026-10-01T19:00:00+00:00",
        "processing",
    )
    if outcome is not None:
        row["delivery_outcome"] = outcome
    fake_supabase_client.seed("reminders", [row])
    delivery = Mock()
    processor = ReminderProcessor(
        fake_supabase_client,
        batch_size=10,
        delivery=delivery,
    )

    assert processor.process_retries(NOW) == 0
    assert processor.reconcile_delivery_outcomes() == 0

    delivery.deliver.assert_not_called()
    assert fake_supabase_client.tables["reminders"][0]["status"] == (
        "processing"
    )


@pytest.mark.parametrize("status", ["sent", "failed", "pending", "cancelled"])
def test_reconcile_ignores_non_processing_reminders(
    fake_supabase_client,
    status,
):
    fake_supabase_client.seed(
        "reminders",
        [
            {
                **reminder_row(
                    REMINDER_A_ID,
                    "2026-10-01T19:00:00+00:00",
                    status,
                ),
                "delivery_outcome": "confirmed",
            }
        ],
    )
    processor = ReminderProcessor(fake_supabase_client, batch_size=10)

    reconciled = processor.reconcile_delivery_outcomes()

    assert reconciled == 0
    assert fake_supabase_client.tables["reminders"][0]["status"] == status


@pytest.mark.parametrize("outcome", ["confirmed", "failed"])
def test_two_workers_reconcile_same_reminder_conditionally(
    fake_supabase_client,
    outcome,
):
    fake_supabase_client.seed(
        "reminders",
        [
            {
                **reminder_row(
                    REMINDER_A_ID,
                    "2026-10-01T19:00:00+00:00",
                    "processing",
                ),
                "claim_token": "claim-reconcile",
                "delivery_outcome": outcome,
            }
        ],
    )
    first_processor = ReminderProcessor(fake_supabase_client, batch_size=10)
    second_processor = ReminderProcessor(fake_supabase_client, batch_size=10)

    assert first_processor.reconcile_delivery_outcomes() == 1
    assert second_processor.reconcile_delivery_outcomes() == 0
    assert len(
        [
            operation
            for operation in fake_supabase_client.operations
            if operation["operation"] == "update"
        ]
    ) == 1


def retryable_reminder_row(
    reminder_id=REMINDER_A_ID,
    retry_count=0,
    next_retry_at="2026-10-01T20:00:00+00:00",
    status="failed",
):
    return {
        **reminder_row(reminder_id, "2026-10-01T19:00:00+00:00", status),
        "delivery_outcome": "failed",
        "delivery_result_at": "2026-10-01T19:01:00+00:00",
        "retry_count": retry_count,
        "next_retry_at": next_retry_at,
        "delivery_failure_class": "retryable",
        "delivery_error_code": "temporary_error",
        "claim_token": "retry-source-claim",
    }


def test_retryable_due_reminder_is_eligible(fake_supabase_client):
    fake_supabase_client.seed("reminders", [retryable_reminder_row()])
    processor = ReminderProcessor(fake_supabase_client, batch_size=10)

    reminders = processor.get_retryable_reminders(NOW)

    assert [reminder["id"] for reminder in reminders] == [REMINDER_A_ID]


@pytest.mark.parametrize(
    "row",
    [
        retryable_reminder_row(
            next_retry_at="2026-10-01T22:00:00+00:00"
        ),
        {
            **retryable_reminder_row(),
            "delivery_failure_class": "permanent",
        },
        {
            **retryable_reminder_row(),
            "delivery_outcome": "unknown",
        },
        {
            **retryable_reminder_row(),
            "delivery_failure_class": None,
        },
        retryable_reminder_row(retry_count=3),
        {
            **retryable_reminder_row(),
            "status": "cancelled",
        },
    ],
)
def test_noneligible_reminders_are_not_selected_for_retry(
    fake_supabase_client,
    row,
):
    fake_supabase_client.seed("reminders", [row])
    processor = ReminderProcessor(fake_supabase_client, batch_size=10)

    assert processor.get_retryable_reminders(NOW) == []


def test_retry_claim_increments_once_and_clears_next_retry_at(
    fake_supabase_client,
):
    row = retryable_reminder_row()
    fake_supabase_client.seed("reminders", [row])
    processor = ReminderProcessor(fake_supabase_client, batch_size=10)

    claimed = processor.claim_retry(row, NOW)

    updated = fake_supabase_client.tables["reminders"][0]
    assert claimed is not None
    assert updated["status"] == "processing"
    assert updated["retry_count"] == 1
    assert updated["next_retry_at"] is None
    assert updated["delivery_outcome"] is None
    assert updated["delivery_result_at"] is None
    assert updated["delivery_failure_class"] is None
    assert updated["delivery_error_code"] is None
    assert updated["claim_token"] == claimed
    assert updated["lease_expires_at"] == "2026-10-01T21:05:00+00:00"


def test_retry_claim_rejects_obsolete_snapshot_token(fake_supabase_client):
    snapshot = retryable_reminder_row()
    fake_supabase_client.seed(
        "reminders",
        [{**snapshot, "claim_token": "current-owner"}],
    )
    processor = ReminderProcessor(fake_supabase_client, batch_size=10)

    claimed = processor.claim_retry(snapshot, NOW)

    updated = fake_supabase_client.tables["reminders"][0]
    assert claimed is None
    assert updated["status"] == "failed"
    assert updated["retry_count"] == 0
    assert updated["claim_token"] == "current-owner"


def test_retry_claim_rejects_null_previous_token(fake_supabase_client):
    row = retryable_reminder_row()
    row["claim_token"] = None
    fake_supabase_client.seed("reminders", [row])
    processor = ReminderProcessor(fake_supabase_client, batch_size=10)

    claimed = processor.claim_retry(row, NOW)

    updated = fake_supabase_client.tables["reminders"][0]
    assert claimed is None
    assert updated["status"] == "failed"
    assert updated["retry_count"] == 0
    assert updated["claim_token"] is None


def test_retry_claim_processing_null_is_ignored_by_recovery(
    fake_supabase_client,
):
    row = retryable_reminder_row()
    fake_supabase_client.seed("reminders", [row])
    processor = ReminderProcessor(fake_supabase_client, batch_size=10)

    assert processor.claim_retry(row, NOW) is not None
    reconciled = processor.reconcile_delivery_outcomes()

    updated = fake_supabase_client.tables["reminders"][0]
    assert reconciled == 0
    assert updated["status"] == "processing"
    assert updated["delivery_outcome"] is None
    assert updated["retry_count"] == 1


def test_second_worker_cannot_claim_same_retry_or_call_delivery(
    fake_supabase_client,
):
    row = retryable_reminder_row()
    fake_supabase_client.seed("reminders", [row])
    first_processor = ReminderProcessor(fake_supabase_client, batch_size=10)
    delivery = Mock()
    second_processor = ReminderProcessor(
        fake_supabase_client,
        batch_size=10,
        delivery=delivery,
    )

    first_claim = first_processor.claim_retry(row, NOW)
    second_claim = second_processor.claim_retry(row, NOW)

    assert first_claim is not None
    assert second_claim is None
    delivery.deliver.assert_not_called()
    assert fake_supabase_client.tables["reminders"][0]["retry_count"] == 1


def test_only_one_worker_executes_claimed_retry(
    fake_supabase_client,
):
    row = retryable_reminder_row()
    fake_supabase_client.seed("reminders", [row])
    first_delivery = Mock()
    first_delivery.deliver.return_value = DeliveryResult.confirmed_result()
    second_delivery = Mock()
    first_processor = ReminderProcessor(
        fake_supabase_client,
        batch_size=10,
        delivery=first_delivery,
    )
    second_processor = ReminderProcessor(
        fake_supabase_client,
        batch_size=10,
        delivery=second_delivery,
    )

    assert first_processor.process_retries(NOW) == 1
    assert second_processor.process_retries(NOW) == 0
    first_delivery.deliver.assert_called_once()
    second_delivery.deliver.assert_not_called()


@pytest.mark.parametrize(
    ("retry_count", "expected_delay"),
    [(0, 30), (1, 60), (2, 120)],
)
def test_retry_backoff_nominal_values(monkeypatch, retry_count, expected_delay):
    monkeypatch.setattr(
        reminder_processor.random,
        "uniform",
        lambda lower, upper: lower,
    )
    monkeypatch.setattr(reminder_processor, "REMINDER_RETRY_JITTER_RATIO", 0)

    assert calculate_retry_delay(retry_count) == expected_delay


def test_retry_backoff_is_capped_at_maximum(monkeypatch):
    monkeypatch.setattr(
        reminder_processor.random,
        "uniform",
        lambda lower, upper: upper,
    )

    assert calculate_retry_delay(10) == 300


def test_retry_backoff_jitter_stays_within_approved_range(monkeypatch):
    bounds = []

    def capture_bounds(lower, upper):
        bounds.extend([lower, upper])
        return (lower + upper) / 2

    monkeypatch.setattr(reminder_processor.random, "uniform", capture_bounds)

    delay = calculate_retry_delay(0)

    assert bounds == [24.0, 36.0]
    assert bounds[0] <= delay <= bounds[1]


def test_retry_confirmation_uses_same_id_and_ends_sent(
    fake_supabase_client,
):
    fake_supabase_client.seed(
        "reminders",
        [retryable_reminder_row()],
    )
    delivery = Mock()
    delivery.deliver.return_value = DeliveryResult.confirmed_result()
    processor = ReminderProcessor(
        fake_supabase_client,
        batch_size=10,
        delivery=delivery,
    )

    processed = processor.process_retries(NOW)

    updated = fake_supabase_client.tables["reminders"][0]
    assert processed == 1
    assert updated["status"] == "sent"
    assert updated["delivery_outcome"] == "confirmed"
    assert updated["next_retry_at"] is None
    assert updated["delivery_failure_class"] is None
    assert updated["delivery_error_code"] is None
    assert delivery.deliver.call_args.args[1] == REMINDER_A_ID


def test_retryable_failure_schedules_next_retry(
    fake_supabase_client,
    monkeypatch,
):
    fake_supabase_client.seed(
        "reminders",
        [retryable_reminder_row(retry_count=0)],
    )
    delivery = Mock()
    delivery.deliver.return_value = DeliveryResult.failed_result(
        DeliveryFailureClass.retryable,
        "temporary_error",
    )
    monkeypatch.setattr(
        reminder_processor,
        "calculate_retry_delay",
        lambda retry_count: 30,
    )
    processor = ReminderProcessor(
        fake_supabase_client,
        batch_size=10,
        delivery=delivery,
    )

    processor.process_retries(NOW)

    updated = fake_supabase_client.tables["reminders"][0]
    assert updated["status"] == "failed"
    assert updated["retry_count"] == 1
    assert updated["delivery_failure_class"] == "retryable"
    assert updated["delivery_error_code"] == "temporary_error"
    assert updated["next_retry_at"]


def test_permanent_retry_failure_has_no_next_retry(fake_supabase_client):
    fake_supabase_client.seed(
        "reminders",
        [retryable_reminder_row()],
    )
    delivery = Mock()
    delivery.deliver.return_value = DeliveryResult.failed_result(
        DeliveryFailureClass.permanent,
        "invalid_request",
    )
    processor = ReminderProcessor(
        fake_supabase_client,
        batch_size=10,
        delivery=delivery,
    )

    processor.process_retries(NOW)

    updated = fake_supabase_client.tables["reminders"][0]
    assert updated["status"] == "failed"
    assert updated["delivery_failure_class"] == "permanent"
    assert updated["delivery_error_code"] == "invalid_request"
    assert updated["next_retry_at"] is None
    assert updated["terminal_reason"] == "permanent_failure"


def test_third_retry_failure_exhausts_retries(fake_supabase_client):
    fake_supabase_client.seed(
        "reminders",
        [retryable_reminder_row(retry_count=2)],
    )
    delivery = Mock()
    delivery.deliver.return_value = DeliveryResult.failed_result(
        DeliveryFailureClass.retryable,
        "temporary_error",
    )
    processor = ReminderProcessor(
        fake_supabase_client,
        batch_size=10,
        delivery=delivery,
    )

    processor.process_retries(NOW)
    updated = fake_supabase_client.tables["reminders"][0]

    assert updated["retry_count"] == 3
    assert updated["delivery_failure_class"] == "retryable"
    assert updated["delivery_error_code"] == "max_retries_exceeded"
    assert updated["terminal_reason"] == "retry_exhausted"
    assert updated["next_retry_at"] is None
    assert processor.process_retries(NOW) == 0


def test_unknown_retry_stays_processing_without_next_retry(
    fake_supabase_client,
):
    fake_supabase_client.seed(
        "reminders",
        [retryable_reminder_row()],
    )
    delivery = Mock()
    delivery.deliver.return_value = DeliveryResult.unknown_result(
        "ambiguous_result"
    )
    processor = ReminderProcessor(
        fake_supabase_client,
        batch_size=10,
        delivery=delivery,
    )

    processor.process_retries(NOW)

    updated = fake_supabase_client.tables["reminders"][0]
    assert updated["status"] == "processing"
    assert updated["delivery_outcome"] == "unknown"
    assert updated["next_retry_at"] is None


def test_retry_result_persistence_failure_is_not_hidden(
    fake_supabase_client,
):
    fake_supabase_client.seed(
        "reminders",
        [retryable_reminder_row()],
    )
    fake_supabase_client.execute_errors = [
        None,
        None,
        RuntimeError("retry persistence failed"),
    ]
    processor = ReminderProcessor(fake_supabase_client, batch_size=10)

    with pytest.raises(RuntimeError, match="retry persistence failed"):
        processor.process_retries(NOW)

    assert fake_supabase_client.tables["reminders"][0]["status"] == "processing"


def test_batch_limits_number_of_processed_reminders(fake_supabase_client):
    fake_supabase_client.seed(
        "reminders",
        [
            reminder_row(REMINDER_A_ID, "2026-10-01T18:00:00+00:00"),
            reminder_row(REMINDER_B_ID, "2026-10-01T19:00:00+00:00"),
            reminder_row(REMINDER_C_ID, "2026-10-01T20:00:00+00:00"),
        ],
    )
    processor = ReminderProcessor(fake_supabase_client, batch_size=2)

    processed = processor.process_due_reminders(NOW)

    assert processed == 2
    statuses = {
        reminder["id"]: reminder["status"]
        for reminder in fake_supabase_client.tables["reminders"]
    }
    assert statuses == {
        REMINDER_A_ID: "sent",
        REMINDER_B_ID: "sent",
        REMINDER_C_ID: "pending",
    }


def test_no_due_reminders_performs_no_updates(fake_supabase_client):
    fake_supabase_client.seed(
        "reminders",
        [reminder_row(REMINDER_A_ID, "2026-10-01T22:00:00+00:00")],
    )
    processor = ReminderProcessor(fake_supabase_client, batch_size=10)

    processed = processor.process_due_reminders(NOW)

    assert processed == 0
    assert [
        operation["operation"]
        for operation in fake_supabase_client.operations
    ] == ["select"]


def test_create_worker_client_uses_privileged_worker_configuration(
    fake_supabase_client,
    monkeypatch,
):
    create_client = Mock(return_value=fake_supabase_client)
    monkeypatch.setattr(reminder_processor, "create_client", create_client)

    client = reminder_processor.create_worker_client()

    assert client is fake_supabase_client
    create_client.assert_called_once_with(
        reminder_processor.SUPABASE_URL,
        reminder_processor.SUPABASE_WORKER_KEY,
    )


def test_create_worker_client_requires_worker_key(monkeypatch):
    monkeypatch.setattr(reminder_processor, "SUPABASE_WORKER_KEY", None)

    with pytest.raises(
        RuntimeError,
        match="SUPABASE_WORKER_KEY is required to run the reminder worker",
    ):
        reminder_processor.create_worker_client()


def test_worker_loop_runs_one_controlled_cycle_and_shuts_down(
    fake_supabase_client,
    monkeypatch,
):
    processor = Mock()
    events = []
    processor.reconcile_delivery_outcomes.side_effect = lambda: events.append(
        "recovery"
    )
    processor.process_retries.side_effect = lambda now: events.append("retries")
    processor.process_due_reminders.side_effect = lambda now: events.append(
        "pending"
    )
    create_client = Mock(return_value=fake_supabase_client)
    monkeypatch.setattr(reminder_worker, "create_worker_client", create_client)
    monkeypatch.setattr(reminder_worker, "ReminderProcessor", Mock(return_value=processor))
    monkeypatch.setattr(
        reminder_worker.time,
        "sleep",
        Mock(side_effect=KeyboardInterrupt),
    )

    reminder_worker.run_worker()

    create_client.assert_called_once_with()
    processor.reconcile_delivery_outcomes.assert_called_once_with()
    processor.recover_expired_leases.assert_called_once()
    processor.process_retries.assert_called_once()
    processor.process_due_reminders.assert_called_once()
    assert events == ["recovery", "retries", "pending"]

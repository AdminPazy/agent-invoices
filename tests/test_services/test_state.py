"""Tests for services/state.py — Firestore-backed state management."""

from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

import pytest

from services.state import StateManager

# Patch the Firestore client before the module under test is imported so that
# no real GCP credentials are needed during test collection.
_FIRESTORE_CLIENT_PATH = "google.cloud.firestore.Client"


@pytest.fixture()
def mock_firestore_client() -> MagicMock:
    """Return a MagicMock that replaces google.cloud.firestore.Client."""
    with patch(_FIRESTORE_CLIENT_PATH) as mock_cls:
        yield mock_cls.return_value


@pytest.fixture()
def state_manager(mock_firestore_client: MagicMock):  # noqa: ANN201
    """Return a StateManager instance wired to the mocked Firestore client."""
    # Import here so the patch above is already active.
    from services.state import StateManager

    manager = StateManager.__new__(StateManager)
    # Manually wire the mocked client and replicate __init__ side effects.
    manager._client = mock_firestore_client
    manager._collection = mock_firestore_client.collection.return_value
    return manager


# ---------------------------------------------------------------------------
# get_last_checked
# ---------------------------------------------------------------------------


class TestGetLastChecked:
    def test_returns_none_when_document_does_not_exist(
        self, state_manager: "StateManager"
    ) -> None:
        """get_last_checked returns None when no Firestore doc exists for the mailbox."""
        snapshot = MagicMock()
        snapshot.exists = False
        state_manager._collection.document.return_value.get.return_value = snapshot

        result = state_manager.get_last_checked("billing@example.com")

        assert result is None

    def test_returns_datetime_when_document_exists(
        self, state_manager: "StateManager"
    ) -> None:
        """get_last_checked returns the stored datetime when the doc exists."""
        stored_dt = datetime(2024, 6, 1, 12, 0, 0, tzinfo=UTC)

        snapshot = MagicMock()
        snapshot.exists = True
        snapshot.to_dict.return_value = {"last_checked": stored_dt}
        state_manager._collection.document.return_value.get.return_value = snapshot

        result = state_manager.get_last_checked("billing@example.com")

        assert result == stored_dt

    def test_returns_none_when_last_checked_field_is_missing(
        self, state_manager: "StateManager"
    ) -> None:
        """get_last_checked returns None when the doc exists but has no last_checked field."""
        snapshot = MagicMock()
        snapshot.exists = True
        snapshot.to_dict.return_value = {}
        state_manager._collection.document.return_value.get.return_value = snapshot

        result = state_manager.get_last_checked("billing@example.com")

        assert result is None

    def test_attaches_utc_timezone_to_naive_datetime(
        self, state_manager: "StateManager"
    ) -> None:
        """get_last_checked adds UTC tzinfo to naive datetimes returned by Firestore."""
        naive_dt = datetime(2024, 6, 1, 12, 0, 0)  # no tzinfo

        snapshot = MagicMock()
        snapshot.exists = True
        snapshot.to_dict.return_value = {"last_checked": naive_dt}
        state_manager._collection.document.return_value.get.return_value = snapshot

        result = state_manager.get_last_checked("billing@example.com")

        assert result is not None
        assert result.tzinfo == UTC


# ---------------------------------------------------------------------------
# set_last_checked
# ---------------------------------------------------------------------------


class TestSetLastChecked:
    def test_upserts_document_with_timestamp(
        self, state_manager: "StateManager"
    ) -> None:
        """set_last_checked calls Firestore set() with the correct payload."""
        timestamp = datetime(2024, 6, 1, 12, 0, 0, tzinfo=UTC)
        doc_mock = MagicMock()
        state_manager._collection.document.return_value = doc_mock

        state_manager.set_last_checked("billing@example.com", timestamp)

        doc_mock.set.assert_called_once_with(
            {"last_checked": timestamp},
            merge=True,
        )

    def test_uses_correct_document_id_prefix(
        self, state_manager: "StateManager"
    ) -> None:
        """set_last_checked addresses the document using the mailbox__ prefix."""
        timestamp = datetime(2024, 6, 1, tzinfo=UTC)

        state_manager.set_last_checked("admin@example.com", timestamp)

        state_manager._collection.document.assert_called_with(
            "mailbox__admin@example.com"
        )


# ---------------------------------------------------------------------------
# is_message_processed
# ---------------------------------------------------------------------------


class TestIsMessageProcessed:
    def test_returns_false_when_document_does_not_exist(
        self, state_manager: "StateManager"
    ) -> None:
        """is_message_processed returns False when no record exists for the message ID."""
        snapshot = MagicMock()
        snapshot.exists = False
        state_manager._collection.document.return_value.get.return_value = snapshot

        result = state_manager.is_message_processed("msg-abc-123")

        assert result is False

    def test_returns_true_when_document_exists(
        self, state_manager: "StateManager"
    ) -> None:
        """is_message_processed returns True when a record exists for the message ID."""
        snapshot = MagicMock()
        snapshot.exists = True
        state_manager._collection.document.return_value.get.return_value = snapshot

        result = state_manager.is_message_processed("msg-abc-123")

        assert result is True

    def test_uses_correct_document_id_prefix(
        self, state_manager: "StateManager"
    ) -> None:
        """is_message_processed addresses the document using the message__ prefix."""
        snapshot = MagicMock()
        snapshot.exists = False
        state_manager._collection.document.return_value.get.return_value = snapshot

        state_manager.is_message_processed("msg-xyz-999")

        state_manager._collection.document.assert_called_with("message__msg-xyz-999")


# ---------------------------------------------------------------------------
# mark_message_processed
# ---------------------------------------------------------------------------


class TestMarkMessageProcessed:
    def test_creates_document_with_metadata_and_processed_at(
        self, state_manager: "StateManager"
    ) -> None:
        """mark_message_processed writes metadata plus a processed_at timestamp."""
        doc_mock = MagicMock()
        state_manager._collection.document.return_value = doc_mock

        metadata = {"mailbox": "billing@example.com", "subject": "Invoice #42"}
        state_manager.mark_message_processed("msg-abc-123", metadata)

        doc_mock.set.assert_called_once()
        call_args = doc_mock.set.call_args[0][0]

        assert call_args["mailbox"] == "billing@example.com"
        assert call_args["subject"] == "Invoice #42"
        assert "processed_at" in call_args
        assert isinstance(call_args["processed_at"], datetime)
        assert call_args["processed_at"].tzinfo == UTC

    def test_uses_correct_document_id_prefix(
        self, state_manager: "StateManager"
    ) -> None:
        """mark_message_processed addresses the document using the message__ prefix."""
        state_manager.mark_message_processed("msg-abc-123", {})

        state_manager._collection.document.assert_called_with("message__msg-abc-123")

    def test_method_processed_at_overrides_metadata_value(
        self, state_manager: "StateManager"
    ) -> None:
        """processed_at set by mark_message_processed always overrides any value in metadata.

        The implementation spreads metadata first, then explicitly sets processed_at,
        so the caller cannot override the canonical timestamp.
        """
        doc_mock = MagicMock()
        state_manager._collection.document.return_value = doc_mock

        # A year-2000 timestamp that is clearly distinguishable from "now".
        caller_dt = datetime(2000, 1, 1, tzinfo=UTC)
        state_manager.mark_message_processed(
            "msg-abc-123", {"processed_at": caller_dt}
        )

        call_args = doc_mock.set.call_args[0][0]
        stored_dt: datetime = call_args["processed_at"]

        # The stored timestamp must be recent (i.e. from datetime.now), not year 2000.
        assert stored_dt.year > 2000


# ---------------------------------------------------------------------------
# is_invoice_logged
# ---------------------------------------------------------------------------


class TestIsInvoiceLogged:
    def test_returns_false_when_document_does_not_exist(
        self, state_manager: "StateManager"
    ) -> None:
        """is_invoice_logged returns False when no record exists for the dedup key."""
        snapshot = MagicMock()
        snapshot.exists = False
        state_manager._collection.document.return_value.get.return_value = snapshot

        result = state_manager.is_invoice_logged("acme|INV-001|2024-06-01|100.00")

        assert result is False

    def test_returns_true_when_document_exists(
        self, state_manager: "StateManager"
    ) -> None:
        """is_invoice_logged returns True when a record exists for the dedup key."""
        snapshot = MagicMock()
        snapshot.exists = True
        state_manager._collection.document.return_value.get.return_value = snapshot

        result = state_manager.is_invoice_logged("acme|INV-001|2024-06-01|100.00")

        assert result is True

    def test_uses_correct_document_id_prefix(
        self, state_manager: "StateManager"
    ) -> None:
        """is_invoice_logged addresses the document using the invoice_log__ prefix."""
        snapshot = MagicMock()
        snapshot.exists = False
        state_manager._collection.document.return_value.get.return_value = snapshot

        state_manager.is_invoice_logged("acme|INV-001|2024-06-01|100.00")

        state_manager._collection.document.assert_called_with(
            "invoice_log__acme|INV-001|2024-06-01|100.00"
        )


# ---------------------------------------------------------------------------
# mark_invoice_logged
# ---------------------------------------------------------------------------


class TestMarkInvoiceLogged:
    def test_creates_document_with_metadata_and_logged_at(
        self, state_manager: "StateManager"
    ) -> None:
        """mark_invoice_logged writes metadata plus a logged_at timestamp."""
        doc_mock = MagicMock()
        state_manager._collection.document.return_value = doc_mock

        metadata = {"mailbox": "billing@example.com", "department": "Tecnología"}
        state_manager.mark_invoice_logged("acme|INV-001|2024-06-01|100.00", metadata)

        doc_mock.set.assert_called_once()
        call_args = doc_mock.set.call_args[0][0]

        assert call_args["mailbox"] == "billing@example.com"
        assert call_args["department"] == "Tecnología"
        assert "logged_at" in call_args
        assert isinstance(call_args["logged_at"], datetime)
        assert call_args["logged_at"].tzinfo == UTC

    def test_uses_correct_document_id_prefix(
        self, state_manager: "StateManager"
    ) -> None:
        """mark_invoice_logged addresses the document using the invoice_log__ prefix."""
        state_manager.mark_invoice_logged("acme|INV-001|2024-06-01|100.00", {})

        state_manager._collection.document.assert_called_with(
            "invoice_log__acme|INV-001|2024-06-01|100.00"
        )

    def test_logged_at_overrides_metadata_value(
        self, state_manager: "StateManager"
    ) -> None:
        """logged_at set by mark_invoice_logged always overrides any value in metadata.

        The implementation spreads metadata first, then explicitly sets logged_at,
        so the caller cannot override the canonical timestamp.
        """
        doc_mock = MagicMock()
        state_manager._collection.document.return_value = doc_mock

        # A year-2000 timestamp that is clearly distinguishable from "now".
        caller_dt = datetime(2000, 1, 1, tzinfo=UTC)
        state_manager.mark_invoice_logged(
            "acme|INV-001|2024-06-01|100.00", {"logged_at": caller_dt}
        )

        call_args = doc_mock.set.call_args[0][0]
        stored_dt: datetime = call_args["logged_at"]

        # The stored timestamp must be recent (i.e. from datetime.now), not year 2000.
        assert stored_dt.year > 2000

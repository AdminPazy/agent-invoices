"""Firestore-backed state management for mailbox timestamps and message deduplication."""

import logging
from datetime import UTC, datetime
from typing import Any

from google.cloud import firestore

from config import settings

logger = logging.getLogger(__name__)

# Document ID prefixes to namespace different record types within one collection.
_MAILBOX_PREFIX = "mailbox__"
_MESSAGE_PREFIX = "message__"
_INVOICE_LOG_PREFIX = "invoice_log__"


class StateManager:
    """Manages persistent agent state in Firestore.

    Tracks the last-checked timestamp per mailbox and deduplicates
    processed messages by their Gmail message ID.

    Document layout inside `settings.firestore_collection`:
        mailbox__{mailbox_address}  — stores last_checked datetime
        message__{gmail_message_id} — stores processed_at + caller-supplied metadata
    """

    def __init__(self) -> None:
        self._client = firestore.Client(project=settings.google_cloud_project)
        self._collection = self._client.collection(settings.firestore_collection)

    # ------------------------------------------------------------------
    # Mailbox timestamps
    # ------------------------------------------------------------------

    def get_last_checked(self, mailbox: str) -> datetime | None:
        """Return the last-checked timestamp for a mailbox, or None if never checked.

        Args:
            mailbox: The email address of the monitored mailbox.

        Returns:
            A timezone-aware datetime if the record exists, otherwise None.
        """
        snapshot = self._collection.document(f"{_MAILBOX_PREFIX}{mailbox}").get()  # type: ignore[union-attr]
        if not snapshot.exists:  # type: ignore[union-attr]
            return None

        data = snapshot.to_dict() or {}  # type: ignore[union-attr]
        value = data.get("last_checked")
        if not isinstance(value, datetime):
            return None

        # Firestore returns timezone-aware datetimes, but ensure UTC just in case.
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value

    def set_last_checked(self, mailbox: str, timestamp: datetime) -> None:
        """Upsert the last-checked timestamp for a mailbox.

        Args:
            mailbox: The email address of the monitored mailbox.
            timestamp: The timestamp of the most recently processed email.
        """
        self._collection.document(f"{_MAILBOX_PREFIX}{mailbox}").set(
            {"last_checked": timestamp},
            merge=True,
        )
        logger.info("Updated last_checked for %s to %s", mailbox, timestamp)

    # ------------------------------------------------------------------
    # Message deduplication
    # ------------------------------------------------------------------

    def is_message_processed(self, message_id: str) -> bool:
        """Return True if the given Gmail message ID has already been processed.

        Args:
            message_id: The Gmail message ID to check.

        Returns:
            True if a record exists for this message ID, False otherwise.
        """
        snapshot = self._collection.document(f"{_MESSAGE_PREFIX}{message_id}").get()  # type: ignore[union-attr]
        return snapshot.exists  # type: ignore[union-attr]

    def mark_message_processed(self, message_id: str, metadata: dict[str, Any]) -> None:
        """Record a Gmail message as processed to prevent duplicate handling.

        Args:
            message_id: The Gmail message ID.
            metadata: Arbitrary metadata to store alongside the record
                      (e.g. mailbox, subject, extracted invoice data).
        """
        self._collection.document(f"{_MESSAGE_PREFIX}{message_id}").set(
            {
                **metadata,
                "processed_at": datetime.now(tz=UTC),
            }
        )
        logger.info("Marked message %s as processed", message_id)

    # ------------------------------------------------------------------
    # Invoice-level deduplication (by content, not message ID)
    # ------------------------------------------------------------------

    def is_invoice_logged(self, dedup_key: str) -> bool:
        """Return True if an invoice with this dedup key has already been logged.

        This catches duplicates across mailboxes (same invoice, different message IDs)
        and across re-runs after Firestore state resets.

        Args:
            dedup_key: A content-based key built from vendor|invoice_number|date|amount.

        Returns:
            True if a record exists for this dedup key, False otherwise.
        """
        snapshot = self._collection.document(f"{_INVOICE_LOG_PREFIX}{dedup_key}").get()  # type: ignore[union-attr]
        return snapshot.exists  # type: ignore[union-attr]

    def mark_invoice_logged(self, dedup_key: str, metadata: dict[str, Any]) -> None:
        """Record an invoice as logged to prevent duplicate Sheet rows.

        Args:
            dedup_key: A content-based key built from vendor|invoice_number|date|amount.
            metadata: Arbitrary metadata to store (e.g. message_id, mailbox, department).
        """
        self._collection.document(f"{_INVOICE_LOG_PREFIX}{dedup_key}").set(
            {
                **metadata,
                "logged_at": datetime.now(tz=UTC),
            }
        )
        logger.info("Marked invoice as logged: %s", dedup_key)

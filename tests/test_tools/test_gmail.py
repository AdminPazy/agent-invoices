"""Tests for tools/gmail.py — scan_mailboxes ADK tool."""

import base64
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_MAILBOX = "billing@example.com"
_MESSAGE_ID = "msg-001"
_ATTACHMENT_ID = "att-001"
_PDF_BYTES = b"%PDF-1.4 fake invoice content"
_LARGE_PDF_BYTES = b"x" * (21 * 1024 * 1024)  # 21 MB — exceeds limit


def _make_tool_context() -> MagicMock:
    """Return a ToolContext mock with a dict-like state attribute."""
    ctx = MagicMock()
    ctx.state = {}
    return ctx


def _make_gmail_service(
    messages: list[dict[str, Any]] | None = None,
    full_message: dict[str, Any] | None = None,
    attachment_data: str | None = None,
) -> MagicMock:
    """Build a layered MagicMock that mimics the Gmail API resource chain."""
    service = MagicMock()

    # messages().list().execute()
    list_execute = MagicMock(return_value={"messages": messages or []})
    service.users.return_value.messages.return_value.list.return_value.execute = list_execute

    # messages().get().execute()
    get_execute = MagicMock(return_value=full_message or {})
    service.users.return_value.messages.return_value.get.return_value.execute = get_execute

    # messages().attachments().get().execute()
    if attachment_data is not None:
        att_execute = MagicMock(return_value={"data": attachment_data})
        att_ref = service.users.return_value.messages.return_value.attachments
        att_ref.return_value.get.return_value.execute = att_execute

    return service


def _make_full_message(
    subject: str = "Invoice from Vendor",
    sender: str = "vendor@example.com",
    date: str = "Mon, 10 Mar 2025 10:00:00 +0000",
    mime_type: str = "multipart/mixed",
    attachment_id: str = _ATTACHMENT_ID,
    attachment_size: int = len(_PDF_BYTES),
    filename: str = "invoice.pdf",
    include_pdf_part: bool = True,
) -> dict[str, Any]:
    """Return a minimal Gmail messages.get() response."""
    parts: list[dict[str, Any]] = []

    if include_pdf_part:
        parts.append(
            {
                "mimeType": "application/pdf",
                "filename": filename,
                "body": {"attachmentId": attachment_id, "size": attachment_size},
            }
        )

    return {
        "id": _MESSAGE_ID,
        "payload": {
            "mimeType": mime_type,
            "headers": [
                {"name": "Subject", "value": subject},
                {"name": "From", "value": sender},
                {"name": "Date", "value": date},
            ],
            "parts": parts,
        },
    }


def _b64_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("utf-8")


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def tool_context() -> MagicMock:
    return _make_tool_context()


@pytest.fixture()
def valid_extraction_result() -> dict[str, Any]:
    return {
        "is_invoice": True,
        "vendor_name": "ACME Corp",
        "invoice_number": "INV-2025-001",
        "amount": 1500.00,
        "currency": "USD",
        "invoice_date": "2025-03-01",
        "description": "Software licences Q1 2025",
        "confidence": 0.95,
    }


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestScanMailboxesSuccess:
    """scan_mailboxes finds invoices and returns structured data."""

    @patch("tools.gmail.StateManager")
    @patch("tools.gmail.get_gmail_service")
    @patch("tools.gmail.extract_invoice_data")
    @patch("tools.gmail.settings")
    def test_returns_invoice_record_with_all_fields(
        self,
        mock_settings: MagicMock,
        mock_extract: MagicMock,
        mock_get_service: MagicMock,
        mock_state_cls: MagicMock,
        tool_context: MagicMock,
        valid_extraction_result: dict[str, Any],
    ) -> None:
        mock_settings.mailbox_list = [_MAILBOX]

        state_manager = MagicMock()
        state_manager.get_last_checked.return_value = datetime(
            2025, 3, 1, tzinfo=UTC
        )
        state_manager.is_message_processed.return_value = False
        mock_state_cls.return_value = state_manager

        full_msg = _make_full_message()
        service = _make_gmail_service(
            messages=[{"id": _MESSAGE_ID}],
            full_message=full_msg,
            attachment_data=_b64_encode(_PDF_BYTES),
        )
        mock_get_service.return_value = service
        mock_extract.return_value = valid_extraction_result

        from tools.gmail import scan_mailboxes

        result = scan_mailboxes(tool_context)

        assert result["status"] == "success"
        assert len(result["invoices_found"]) == 1
        assert result["errors"] == []

        invoice = result["invoices_found"][0]
        assert invoice["message_id"] == _MESSAGE_ID
        assert invoice["mailbox"] == _MAILBOX
        assert invoice["subject"] == "Invoice from Vendor"
        assert invoice["sender"] == "vendor@example.com"
        assert invoice["filename"] == "invoice.pdf"
        assert invoice["vendor_name"] == "ACME Corp"
        assert invoice["invoice_number"] == "INV-2025-001"
        assert invoice["amount"] == 1500.00
        assert invoice["currency"] == "USD"
        assert invoice["invoice_date"] == "2025-03-01"
        assert invoice["description"] == "Software licences Q1 2025"
        assert invoice["department"] == ""
        assert invoice["confidence"] == 0.95

    @patch("tools.gmail.StateManager")
    @patch("tools.gmail.get_gmail_service")
    @patch("tools.gmail.extract_invoice_data")
    @patch("tools.gmail.settings")
    def test_pdf_bytes_stored_in_tool_context_state(
        self,
        mock_settings: MagicMock,
        mock_extract: MagicMock,
        mock_get_service: MagicMock,
        mock_state_cls: MagicMock,
        tool_context: MagicMock,
        valid_extraction_result: dict[str, Any],
    ) -> None:
        mock_settings.mailbox_list = [_MAILBOX]

        state_manager = MagicMock()
        state_manager.get_last_checked.return_value = datetime(2025, 3, 1, tzinfo=UTC)
        state_manager.is_message_processed.return_value = False
        mock_state_cls.return_value = state_manager

        service = _make_gmail_service(
            messages=[{"id": _MESSAGE_ID}],
            full_message=_make_full_message(),
            attachment_data=_b64_encode(_PDF_BYTES),
        )
        mock_get_service.return_value = service
        mock_extract.return_value = valid_extraction_result

        from tools.gmail import scan_mailboxes

        scan_mailboxes(tool_context)

        state_key = f"temp:pdf_{_MESSAGE_ID}"
        assert state_key in tool_context.state
        stored_bytes = base64.b64decode(tool_context.state[state_key])
        assert stored_bytes == _PDF_BYTES

    @patch("tools.gmail.StateManager")
    @patch("tools.gmail.get_gmail_service")
    @patch("tools.gmail.extract_invoice_data")
    @patch("tools.gmail.settings")
    def test_last_checked_updated_after_scan(
        self,
        mock_settings: MagicMock,
        mock_extract: MagicMock,
        mock_get_service: MagicMock,
        mock_state_cls: MagicMock,
        tool_context: MagicMock,
        valid_extraction_result: dict[str, Any],
    ) -> None:
        mock_settings.mailbox_list = [_MAILBOX]

        state_manager = MagicMock()
        state_manager.get_last_checked.return_value = datetime(2025, 3, 1, tzinfo=UTC)
        state_manager.is_message_processed.return_value = False
        mock_state_cls.return_value = state_manager

        service = _make_gmail_service(
            messages=[{"id": _MESSAGE_ID}],
            full_message=_make_full_message(),
            attachment_data=_b64_encode(_PDF_BYTES),
        )
        mock_get_service.return_value = service
        mock_extract.return_value = valid_extraction_result

        from tools.gmail import scan_mailboxes

        scan_mailboxes(tool_context)

        state_manager.set_last_checked.assert_called_once()
        called_mailbox, called_ts = state_manager.set_last_checked.call_args[0]
        assert called_mailbox == _MAILBOX
        assert isinstance(called_ts, datetime)
        assert called_ts.tzinfo is not None

    @patch("tools.gmail.StateManager")
    @patch("tools.gmail.get_gmail_service")
    @patch("tools.gmail.extract_invoice_data")
    @patch("tools.gmail.settings")
    def test_never_checked_mailbox_defaults_to_jan_2026(
        self,
        mock_settings: MagicMock,
        mock_extract: MagicMock,
        mock_get_service: MagicMock,
        mock_state_cls: MagicMock,
        tool_context: MagicMock,
        valid_extraction_result: dict[str, Any],
    ) -> None:
        mock_settings.mailbox_list = [_MAILBOX]

        state_manager = MagicMock()
        state_manager.get_last_checked.return_value = None  # never checked
        state_manager.is_message_processed.return_value = False
        mock_state_cls.return_value = state_manager

        service = _make_gmail_service(messages=[], full_message={})
        mock_get_service.return_value = service
        mock_extract.return_value = valid_extraction_result

        from tools.gmail import scan_mailboxes

        before = datetime.now(tz=UTC)
        scan_mailboxes(tool_context)
        after = datetime.now(tz=UTC)

        # Verify that list() was called with an `after:` epoch of 2026-01-01.
        list_call_kwargs = (
            service.users.return_value.messages.return_value.list.call_args[1]
        )
        query: str = list_call_kwargs["q"]
        assert "after:" in query
        epoch_str = query.split("after:")[1].strip()
        epoch = int(epoch_str)
        query_dt = datetime.fromtimestamp(epoch, tz=UTC)
        expected = datetime(2026, 1, 1, tzinfo=UTC)
        assert query_dt == expected


class TestIdempotency:
    """Already processed messages are skipped."""

    @patch("tools.gmail.StateManager")
    @patch("tools.gmail.get_gmail_service")
    @patch("tools.gmail.extract_invoice_data")
    @patch("tools.gmail.settings")
    def test_processed_message_is_skipped(
        self,
        mock_settings: MagicMock,
        mock_extract: MagicMock,
        mock_get_service: MagicMock,
        mock_state_cls: MagicMock,
        tool_context: MagicMock,
    ) -> None:
        mock_settings.mailbox_list = [_MAILBOX]

        state_manager = MagicMock()
        state_manager.get_last_checked.return_value = datetime(2025, 3, 1, tzinfo=UTC)
        state_manager.is_message_processed.return_value = True  # already done
        mock_state_cls.return_value = state_manager

        service = _make_gmail_service(messages=[{"id": _MESSAGE_ID}])
        mock_get_service.return_value = service

        from tools.gmail import scan_mailboxes

        result = scan_mailboxes(tool_context)

        assert result["invoices_found"] == []
        mock_extract.assert_not_called()
        # messages().get() should NOT have been called
        service.users.return_value.messages.return_value.get.assert_not_called()

    @patch("tools.gmail.StateManager")
    @patch("tools.gmail.get_gmail_service")
    @patch("tools.gmail.extract_invoice_data")
    @patch("tools.gmail.settings")
    def test_processed_message_marked_after_processing(
        self,
        mock_settings: MagicMock,
        mock_extract: MagicMock,
        mock_get_service: MagicMock,
        mock_state_cls: MagicMock,
        tool_context: MagicMock,
        valid_extraction_result: dict[str, Any],
    ) -> None:
        mock_settings.mailbox_list = [_MAILBOX]

        state_manager = MagicMock()
        state_manager.get_last_checked.return_value = datetime(2025, 3, 1, tzinfo=UTC)
        state_manager.is_message_processed.return_value = False
        mock_state_cls.return_value = state_manager

        service = _make_gmail_service(
            messages=[{"id": _MESSAGE_ID}],
            full_message=_make_full_message(),
            attachment_data=_b64_encode(_PDF_BYTES),
        )
        mock_get_service.return_value = service
        mock_extract.return_value = valid_extraction_result

        from tools.gmail import scan_mailboxes

        scan_mailboxes(tool_context)

        state_manager.mark_message_processed.assert_called_once()
        call_args = state_manager.mark_message_processed.call_args[0]
        assert call_args[0] == _MESSAGE_ID


class TestNonInvoiceFiltering:
    """Non-invoice PDFs are filtered out."""

    @patch("tools.gmail.StateManager")
    @patch("tools.gmail.get_gmail_service")
    @patch("tools.gmail.extract_invoice_data")
    @patch("tools.gmail.settings")
    def test_non_invoice_pdf_excluded_from_results(
        self,
        mock_settings: MagicMock,
        mock_extract: MagicMock,
        mock_get_service: MagicMock,
        mock_state_cls: MagicMock,
        tool_context: MagicMock,
    ) -> None:
        mock_settings.mailbox_list = [_MAILBOX]

        state_manager = MagicMock()
        state_manager.get_last_checked.return_value = datetime(2025, 3, 1, tzinfo=UTC)
        state_manager.is_message_processed.return_value = False
        mock_state_cls.return_value = state_manager

        service = _make_gmail_service(
            messages=[{"id": _MESSAGE_ID}],
            full_message=_make_full_message(),
            attachment_data=_b64_encode(_PDF_BYTES),
        )
        mock_get_service.return_value = service
        mock_extract.return_value = {"is_invoice": False, "error": "not_an_invoice"}

        from tools.gmail import scan_mailboxes

        result = scan_mailboxes(tool_context)

        assert result["status"] == "success"
        assert result["invoices_found"] == []
        assert result["errors"] == []

    @patch("tools.gmail.StateManager")
    @patch("tools.gmail.get_gmail_service")
    @patch("tools.gmail.extract_invoice_data")
    @patch("tools.gmail.settings")
    def test_pdf_too_large_is_skipped(
        self,
        mock_settings: MagicMock,
        mock_extract: MagicMock,
        mock_get_service: MagicMock,
        mock_state_cls: MagicMock,
        tool_context: MagicMock,
    ) -> None:
        mock_settings.mailbox_list = [_MAILBOX]

        state_manager = MagicMock()
        state_manager.get_last_checked.return_value = datetime(2025, 3, 1, tzinfo=UTC)
        state_manager.is_message_processed.return_value = False
        mock_state_cls.return_value = state_manager

        # Attachment size reported in the message body exceeds 20 MB.
        large_size = 21 * 1024 * 1024
        full_msg = _make_full_message(attachment_size=large_size)
        service = _make_gmail_service(
            messages=[{"id": _MESSAGE_ID}],
            full_message=full_msg,
            attachment_data=_b64_encode(b"stub"),
        )
        mock_get_service.return_value = service

        from tools.gmail import scan_mailboxes

        result = scan_mailboxes(tool_context)

        assert result["invoices_found"] == []
        mock_extract.assert_not_called()

    @patch("tools.gmail.StateManager")
    @patch("tools.gmail.get_gmail_service")
    @patch("tools.gmail.extract_invoice_data")
    @patch("tools.gmail.settings")
    def test_message_without_pdf_parts_is_ignored(
        self,
        mock_settings: MagicMock,
        mock_extract: MagicMock,
        mock_get_service: MagicMock,
        mock_state_cls: MagicMock,
        tool_context: MagicMock,
    ) -> None:
        mock_settings.mailbox_list = [_MAILBOX]

        state_manager = MagicMock()
        state_manager.get_last_checked.return_value = datetime(2025, 3, 1, tzinfo=UTC)
        state_manager.is_message_processed.return_value = False
        mock_state_cls.return_value = state_manager

        full_msg = _make_full_message(include_pdf_part=False)
        service = _make_gmail_service(
            messages=[{"id": _MESSAGE_ID}],
            full_message=full_msg,
        )
        mock_get_service.return_value = service

        from tools.gmail import scan_mailboxes

        result = scan_mailboxes(tool_context)

        assert result["invoices_found"] == []
        mock_extract.assert_not_called()


class TestErrorHandling:
    """Gmail API errors are handled gracefully — logged, not raised."""

    @patch("tools.gmail.StateManager")
    @patch("tools.gmail.get_gmail_service")
    @patch("tools.gmail.settings")
    def test_gmail_auth_error_recorded_in_errors(
        self,
        mock_settings: MagicMock,
        mock_get_service: MagicMock,
        mock_state_cls: MagicMock,
        tool_context: MagicMock,
    ) -> None:
        mock_settings.mailbox_list = [_MAILBOX]

        state_manager = MagicMock()
        state_manager.get_last_checked.return_value = datetime(2025, 3, 1, tzinfo=UTC)
        mock_state_cls.return_value = state_manager

        mock_get_service.side_effect = Exception("credentials error")

        from tools.gmail import scan_mailboxes

        result = scan_mailboxes(tool_context)

        assert result["status"] == "partial_failure"
        assert result["invoices_found"] == []
        assert len(result["errors"]) == 1
        assert result["errors"][0]["mailbox"] == _MAILBOX
        assert result["errors"][0]["error"] == "auth_error"

    @patch("tools.gmail.StateManager")
    @patch("tools.gmail.get_gmail_service")
    @patch("tools.gmail.settings")
    def test_gmail_list_api_error_recorded_in_errors(
        self,
        mock_settings: MagicMock,
        mock_get_service: MagicMock,
        mock_state_cls: MagicMock,
        tool_context: MagicMock,
    ) -> None:
        mock_settings.mailbox_list = [_MAILBOX]

        state_manager = MagicMock()
        state_manager.get_last_checked.return_value = datetime(2025, 3, 1, tzinfo=UTC)
        mock_state_cls.return_value = state_manager

        service = MagicMock()
        service.users.return_value.messages.return_value.list.return_value.execute.side_effect = (
            Exception("API quota exceeded")
        )
        mock_get_service.return_value = service

        from tools.gmail import scan_mailboxes

        result = scan_mailboxes(tool_context)

        assert result["status"] == "partial_failure"
        assert result["invoices_found"] == []
        assert result["errors"][0]["error"] == "gmail_list_error"

    @patch("tools.gmail.StateManager")
    @patch("tools.gmail.get_gmail_service")
    @patch("tools.gmail.extract_invoice_data")
    @patch("tools.gmail.settings")
    def test_gmail_get_error_recorded_per_message(
        self,
        mock_settings: MagicMock,
        mock_extract: MagicMock,
        mock_get_service: MagicMock,
        mock_state_cls: MagicMock,
        tool_context: MagicMock,
    ) -> None:
        mock_settings.mailbox_list = [_MAILBOX]

        state_manager = MagicMock()
        state_manager.get_last_checked.return_value = datetime(2025, 3, 1, tzinfo=UTC)
        state_manager.is_message_processed.return_value = False
        mock_state_cls.return_value = state_manager

        service = MagicMock()
        service.users.return_value.messages.return_value.list.return_value.execute.return_value = {
            "messages": [{"id": _MESSAGE_ID}]
        }
        service.users.return_value.messages.return_value.get.return_value.execute.side_effect = (
            Exception("network error")
        )
        mock_get_service.return_value = service

        from tools.gmail import scan_mailboxes

        result = scan_mailboxes(tool_context)

        assert result["status"] == "partial_failure"
        assert result["invoices_found"] == []
        assert result["errors"][0]["message_id"] == _MESSAGE_ID
        assert result["errors"][0]["error"] == "gmail_get_error"
        mock_extract.assert_not_called()

    @patch("tools.gmail.StateManager")
    @patch("tools.gmail.get_gmail_service")
    @patch("tools.gmail.extract_invoice_data")
    @patch("tools.gmail.settings")
    def test_multiple_mailboxes_one_fails_other_succeeds(
        self,
        mock_settings: MagicMock,
        mock_extract: MagicMock,
        mock_get_service: MagicMock,
        mock_state_cls: MagicMock,
        tool_context: MagicMock,
        valid_extraction_result: dict[str, Any],
    ) -> None:
        mailbox_ok = "ok@example.com"
        mailbox_fail = "fail@example.com"
        mock_settings.mailbox_list = [mailbox_fail, mailbox_ok]

        state_manager = MagicMock()
        state_manager.get_last_checked.return_value = datetime(2025, 3, 1, tzinfo=UTC)
        state_manager.is_message_processed.return_value = False
        mock_state_cls.return_value = state_manager

        good_service = _make_gmail_service(
            messages=[{"id": _MESSAGE_ID}],
            full_message=_make_full_message(),
            attachment_data=_b64_encode(_PDF_BYTES),
        )

        def service_factory(mailbox: str) -> Any:
            if mailbox == mailbox_fail:
                raise Exception("auth failed")
            return good_service

        mock_get_service.side_effect = service_factory
        mock_extract.return_value = valid_extraction_result

        from tools.gmail import scan_mailboxes

        result = scan_mailboxes(tool_context)

        assert result["status"] == "partial_failure"
        assert len(result["invoices_found"]) == 1
        assert len(result["errors"]) == 1
        assert result["errors"][0]["mailbox"] == mailbox_fail


class TestEmptyMailbox:
    """Empty mailbox returns empty list."""

    @patch("tools.gmail.StateManager")
    @patch("tools.gmail.get_gmail_service")
    @patch("tools.gmail.extract_invoice_data")
    @patch("tools.gmail.settings")
    def test_empty_mailbox_returns_empty_invoice_list(
        self,
        mock_settings: MagicMock,
        mock_extract: MagicMock,
        mock_get_service: MagicMock,
        mock_state_cls: MagicMock,
        tool_context: MagicMock,
    ) -> None:
        mock_settings.mailbox_list = [_MAILBOX]

        state_manager = MagicMock()
        state_manager.get_last_checked.return_value = datetime(2025, 3, 1, tzinfo=UTC)
        mock_state_cls.return_value = state_manager

        service = _make_gmail_service(messages=[])
        mock_get_service.return_value = service

        from tools.gmail import scan_mailboxes

        result = scan_mailboxes(tool_context)

        assert result["status"] == "success"
        assert result["invoices_found"] == []
        assert result["errors"] == []
        mock_extract.assert_not_called()

    @patch("tools.gmail.StateManager")
    @patch("tools.gmail.get_gmail_service")
    @patch("tools.gmail.extract_invoice_data")
    @patch("tools.gmail.settings")
    def test_no_messages_key_in_response(
        self,
        mock_settings: MagicMock,
        mock_extract: MagicMock,
        mock_get_service: MagicMock,
        mock_state_cls: MagicMock,
        tool_context: MagicMock,
    ) -> None:
        """Gmail returns {} (no messages key) when mailbox is empty."""
        mock_settings.mailbox_list = [_MAILBOX]

        state_manager = MagicMock()
        state_manager.get_last_checked.return_value = datetime(2025, 3, 1, tzinfo=UTC)
        mock_state_cls.return_value = state_manager

        service = MagicMock()
        service.users.return_value.messages.return_value.list.return_value.execute.return_value = {}
        mock_get_service.return_value = service

        from tools.gmail import scan_mailboxes

        result = scan_mailboxes(tool_context)

        assert result["status"] == "success"
        assert result["invoices_found"] == []

    @patch("tools.gmail.StateManager")
    @patch("tools.gmail.get_gmail_service")
    @patch("tools.gmail.settings")
    def test_empty_mailbox_list_returns_success(
        self,
        mock_settings: MagicMock,
        mock_get_service: MagicMock,
        mock_state_cls: MagicMock,
        tool_context: MagicMock,
    ) -> None:
        mock_settings.mailbox_list = []

        from tools.gmail import scan_mailboxes

        result = scan_mailboxes(tool_context)

        assert result["status"] == "success"
        assert result["invoices_found"] == []
        assert result["errors"] == []
        mock_get_service.assert_not_called()

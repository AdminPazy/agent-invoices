"""Tests for tools/forward.py."""

from unittest.mock import MagicMock, patch

from tools.forward import forward_invoice

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_MESSAGE_ID = "msg_abc123"
_MAILBOX = "billing@example.com"
_VENDOR = "Acme Corp"
_AMOUNT = "1,500.00 USD"
_DEPARTMENT = "Operaciones"
_FORWARD_TO = "forward@example.com"

_ORIGINAL_GMAIL_MESSAGE = {
    "payload": {
        "headers": [
            {"name": "Subject", "value": "Invoice #INV-2026-001"},
            {"name": "From", "value": "vendor@acme.com"},
        ]
    }
}


def _make_tool_context(pdf_bytes: bytes | None = b"%PDF-1.4 test content") -> MagicMock:
    ctx = MagicMock()
    state: dict = {}
    if pdf_bytes is not None:
        state[f"temp:pdf_{_MESSAGE_ID}"] = pdf_bytes
    ctx.state = state
    return ctx


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestForwardInvoiceSuccess:
    @patch("tools.forward.get_gmail_service")
    def test_returns_success_status(self, mock_get_service: MagicMock) -> None:
        """Successful forward returns a dict with status 'success'."""
        _setup_mock_gmail(mock_get_service)
        ctx = _make_tool_context()

        result = forward_invoice(_MESSAGE_ID, _MAILBOX, _VENDOR, _AMOUNT, _DEPARTMENT, ctx)

        assert result["status"] == "success"

    @patch("tools.forward.get_gmail_service")
    def test_returns_forwarded_to_email(self, mock_get_service: MagicMock) -> None:
        """Result includes the destination email address from settings."""
        _setup_mock_gmail(mock_get_service)
        ctx = _make_tool_context()

        result = forward_invoice(_MESSAGE_ID, _MAILBOX, _VENDOR, _AMOUNT, _DEPARTMENT, ctx)

        assert result["forwarded_to"] == _FORWARD_TO

    @patch("tools.forward.get_gmail_service")
    def test_subject_format_includes_department_and_original(
        self, mock_get_service: MagicMock
    ) -> None:
        """Forwarded subject follows the '[Factura - {dept}] {original}' pattern."""
        _setup_mock_gmail(mock_get_service)
        ctx = _make_tool_context()

        result = forward_invoice(_MESSAGE_ID, _MAILBOX, _VENDOR, _AMOUNT, _DEPARTMENT, ctx)

        expected_subject = f"[Factura - {_DEPARTMENT}] Invoice #INV-2026-001"
        assert result["subject"] == expected_subject

    @patch("tools.forward.get_gmail_service")
    def test_calls_gmail_send(self, mock_get_service: MagicMock) -> None:
        """Gmail messages().send() is invoked during the forward call."""
        mock_gmail = _setup_mock_gmail(mock_get_service)
        ctx = _make_tool_context()

        # Reset call count accumulated during mock setup
        mock_gmail.reset_mock()

        forward_invoice(_MESSAGE_ID, _MAILBOX, _VENDOR, _AMOUNT, _DEPARTMENT, ctx)

        # Verify send was called with userId and body kwargs
        send_calls = mock_gmail.users().messages().send.call_args_list
        assert any("body" in str(c) for c in send_calls)

    @patch("tools.forward.get_gmail_service")
    def test_missing_pdf_in_state_still_succeeds(self, mock_get_service: MagicMock) -> None:
        """Forward succeeds even when no PDF bytes are present in state."""
        _setup_mock_gmail(mock_get_service)
        ctx = _make_tool_context(pdf_bytes=None)

        result = forward_invoice(_MESSAGE_ID, _MAILBOX, _VENDOR, _AMOUNT, _DEPARTMENT, ctx)

        assert result["status"] == "success"

    @patch("tools.forward.get_gmail_service")
    def test_subject_contains_department(self, mock_get_service: MagicMock) -> None:
        """Department name is embedded in the forwarded subject line."""
        _setup_mock_gmail(mock_get_service)
        ctx = _make_tool_context()

        result = forward_invoice(_MESSAGE_ID, _MAILBOX, _VENDOR, _AMOUNT, "Marketing", ctx)

        assert "Marketing" in result["subject"]

    @patch("tools.forward.get_gmail_service")
    def test_subject_when_original_has_no_subject_header(
        self, mock_get_service: MagicMock
    ) -> None:
        """When the original email has no Subject header, subject falls back to empty string."""
        _setup_mock_gmail(mock_get_service, subject_header=None)
        ctx = _make_tool_context()

        result = forward_invoice(_MESSAGE_ID, _MAILBOX, _VENDOR, _AMOUNT, _DEPARTMENT, ctx)

        assert result["subject"] == f"[Factura - {_DEPARTMENT}] "


class TestForwardInvoiceError:
    @patch("tools.forward.get_gmail_service")
    def test_gmail_api_error_returns_error_status(self, mock_get_service: MagicMock) -> None:
        """When Gmail API raises an exception, the tool returns status 'error'."""
        mock_get_service.side_effect = RuntimeError("Gmail API unavailable")
        ctx = _make_tool_context()

        result = forward_invoice(_MESSAGE_ID, _MAILBOX, _VENDOR, _AMOUNT, _DEPARTMENT, ctx)

        assert result["status"] == "error"

    @patch("tools.forward.get_gmail_service")
    def test_error_result_contains_message_key(self, mock_get_service: MagicMock) -> None:
        """Error result always includes a 'message' key with the error description."""
        mock_get_service.side_effect = RuntimeError("Connection timeout")
        ctx = _make_tool_context()

        result = forward_invoice(_MESSAGE_ID, _MAILBOX, _VENDOR, _AMOUNT, _DEPARTMENT, ctx)

        assert "message" in result
        assert "Connection timeout" in result["message"]

    @patch("tools.forward.get_gmail_service")
    def test_send_failure_returns_error(self, mock_get_service: MagicMock) -> None:
        """When messages().send() raises, the tool catches it and returns error."""
        mock_gmail = _setup_mock_gmail(mock_get_service)
        mock_gmail.users().messages().send().execute.side_effect = Exception("Send failed")
        ctx = _make_tool_context()

        result = forward_invoice(_MESSAGE_ID, _MAILBOX, _VENDOR, _AMOUNT, _DEPARTMENT, ctx)

        assert result["status"] == "error"

    @patch("tools.forward.get_gmail_service")
    def test_error_result_has_no_forwarded_to_key(self, mock_get_service: MagicMock) -> None:
        """Error result does not include 'forwarded_to' — callers must check 'status' first."""
        mock_get_service.side_effect = ValueError("Bad credentials")
        ctx = _make_tool_context()

        result = forward_invoice(_MESSAGE_ID, _MAILBOX, _VENDOR, _AMOUNT, _DEPARTMENT, ctx)

        assert "forwarded_to" not in result


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


def _setup_mock_gmail(
    mock_get_service: MagicMock,
    subject_header: str | None = "Invoice #INV-2026-001",
) -> MagicMock:
    """Configure mock Gmail service with a realistic message metadata response.

    Args:
        mock_get_service: The patched get_gmail_service mock.
        subject_header: Value for the Subject header, or None to omit it.

    Returns:
        The configured mock Gmail service resource.
    """
    headers = [{"name": "From", "value": "vendor@acme.com"}]
    if subject_header is not None:
        headers.insert(0, {"name": "Subject", "value": subject_header})

    message_response = {"payload": {"headers": headers}}

    mock_gmail = MagicMock()
    mock_get_service.return_value = mock_gmail

    mock_gmail.users().messages().get().execute.return_value = message_response
    mock_gmail.users().messages().send().execute.return_value = {"id": "sent_msg_id"}

    return mock_gmail

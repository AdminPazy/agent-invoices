"""Integration tests for process_invoices pipeline: amount validation and dedup."""

import json
from unittest.mock import MagicMock, patch

import pytest

from tools.pipeline import process_invoices

_VALID_INVOICE = {
    "vendor_name": "Acme Corp",
    "description": "Cloud services",
    "mailbox": "billing@example.com",
    "message_id": "msg-123",
    "amount": 1250.00,
    "currency": "EUR",
    "invoice_number": "INV-001",
    "invoice_date": "2026-03-15",
    "filename": "invoice.pdf",
}

_PIPELINE_MODULE = "tools.pipeline"


@pytest.fixture()
def mock_deps():
    """Patch all external dependencies of process_invoices."""
    with (
        patch(f"{_PIPELINE_MODULE}.should_skip_invoice", return_value={"skip": False}),
        patch(f"{_PIPELINE_MODULE}.classify_department", return_value={"department": "Tecnología"}),
        patch(f"{_PIPELINE_MODULE}.upload_to_drive", return_value={"drive_link": "https://drive.google.com/fake"}),
        patch(f"{_PIPELINE_MODULE}.upload_to_gcs", return_value={}),
        patch(f"{_PIPELINE_MODULE}.log_to_sheet", return_value={"status": "success"}) as mock_log,
        patch(f"{_PIPELINE_MODULE}._state_manager") as mock_sm,
    ):
        mock_sm.is_invoice_logged.return_value = False
        ctx = MagicMock(spec=["state"])
        ctx.state = {}
        yield {
            "tool_context": ctx,
            "state_manager": mock_sm,
            "log_to_sheet": mock_log,
        }


def _invoices_json(*invoices: dict) -> str:
    return json.dumps(list(invoices))


class TestProcessInvoicesAmountValidation:
    """Amount validation: invoices with null/zero amount are skipped."""

    def test_skips_invoice_with_null_amount(self, mock_deps: dict) -> None:
        inv = {**_VALID_INVOICE, "amount": None}
        result = process_invoices(_invoices_json(inv), mock_deps["tool_context"])

        assert result["processed"] == 0
        assert result["skipped_no_amount"] == 1

    def test_skips_invoice_with_zero_amount(self, mock_deps: dict) -> None:
        inv = {**_VALID_INVOICE, "amount": 0}
        result = process_invoices(_invoices_json(inv), mock_deps["tool_context"])

        assert result["processed"] == 0
        assert result["skipped_no_amount"] == 1

    def test_processes_invoice_with_valid_amount(self, mock_deps: dict) -> None:
        result = process_invoices(_invoices_json(_VALID_INVOICE), mock_deps["tool_context"])

        assert result["processed"] == 1
        assert result["skipped_no_amount"] == 0


class TestProcessInvoicesDedup:
    """Dedup: invoices already logged in Firestore are skipped."""

    def test_skips_duplicate_invoice(self, mock_deps: dict) -> None:
        mock_deps["state_manager"].is_invoice_logged.return_value = True
        result = process_invoices(_invoices_json(_VALID_INVOICE), mock_deps["tool_context"])

        assert result["processed"] == 0
        assert result["skipped_duplicate"] == 1

    def test_marks_invoice_as_logged_after_processing(self, mock_deps: dict) -> None:
        process_invoices(_invoices_json(_VALID_INVOICE), mock_deps["tool_context"])

        mock_deps["state_manager"].mark_invoice_logged.assert_called_once()
        call_args = mock_deps["state_manager"].mark_invoice_logged.call_args
        # First positional arg is the dedup key
        assert "acme corp" in call_args[0][0]
        # Second positional arg is metadata dict with message_id
        assert call_args[0][1]["message_id"] == "msg-123"

    def test_passes_message_id_to_log_to_sheet(self, mock_deps: dict) -> None:
        process_invoices(_invoices_json(_VALID_INVOICE), mock_deps["tool_context"])

        mock_deps["log_to_sheet"].assert_called_once()
        call_kwargs = mock_deps["log_to_sheet"].call_args
        assert call_kwargs.kwargs.get("message_id") == "msg-123"

"""Tests for services/extraction.py — invoice data extraction via Gemini Vision."""

import json
from typing import Any
from unittest.mock import MagicMock, patch

from services.extraction import MAX_PDF_SIZE_BYTES, extract_invoice_data

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

MINIMAL_PDF = b"%PDF-1.4 fake pdf content"


def _make_genai_response(payload: dict[str, Any]) -> MagicMock:
    """Return a mock that mimics the genai response object."""
    mock_response = MagicMock()
    mock_response.text = json.dumps(payload)
    return mock_response


def _patch_genai(response: MagicMock) -> Any:
    """Patch google.genai.Client so generate_content returns *response*."""
    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = response
    return patch("services.extraction.genai.Client", return_value=mock_client)


# ---------------------------------------------------------------------------
# Successful extraction
# ---------------------------------------------------------------------------


def test_successful_extraction_returns_all_fields() -> None:
    """When Gemini returns a well-formed invoice JSON, all fields are forwarded."""
    gemini_payload = {
        "is_invoice": True,
        "vendor_name": "Acme Corp",
        "invoice_number": "INV-001",
        "amount": 1500.00,
        "currency": "USD",
        "invoice_date": "2024-01-15",
        "description": "Software licenses Q1",
        "confidence": 0.95,
    }
    mock_response = _make_genai_response(gemini_payload)

    with _patch_genai(mock_response):
        result = extract_invoice_data(MINIMAL_PDF, "invoice.pdf")

    assert result["is_invoice"] is True
    assert result["vendor_name"] == "Acme Corp"
    assert result["invoice_number"] == "INV-001"
    assert result["amount"] == 1500.00
    assert result["currency"] == "USD"
    assert result["invoice_date"] == "2024-01-15"
    assert result["description"] == "Software licenses Q1"
    assert result["confidence"] == 0.95
    assert "needs_review" not in result


# ---------------------------------------------------------------------------
# Non-invoice PDF
# ---------------------------------------------------------------------------


def test_non_invoice_pdf_returns_error_dict() -> None:
    """When Gemini determines the document is not an invoice, return error dict."""
    gemini_payload = {"is_invoice": False, "error": "not_an_invoice"}
    mock_response = _make_genai_response(gemini_payload)

    with _patch_genai(mock_response):
        result = extract_invoice_data(MINIMAL_PDF, "contract.pdf")

    assert result["is_invoice"] is False
    assert result["error"] == "not_an_invoice"


# ---------------------------------------------------------------------------
# PDF size limit
# ---------------------------------------------------------------------------


def test_pdf_over_20mb_returns_size_error() -> None:
    """PDFs larger than 20 MB must be rejected before calling the API."""
    oversized_pdf = b"x" * (MAX_PDF_SIZE_BYTES + 1)

    with patch("services.extraction.genai.Client") as mock_client_cls:
        result = extract_invoice_data(oversized_pdf, "huge_invoice.pdf")
        mock_client_cls.assert_not_called()

    assert result["is_invoice"] is False
    assert result["error"] == "pdf_too_large"


def test_pdf_exactly_at_limit_is_accepted() -> None:
    """PDFs at exactly 20 MB should not be rejected by the size check."""
    exact_size_pdf = b"x" * MAX_PDF_SIZE_BYTES
    gemini_payload = {
        "is_invoice": True,
        "vendor_name": "Borderline Inc",
        "invoice_number": "INV-LIMIT",
        "amount": 99.99,
        "currency": "EUR",
        "invoice_date": "2024-06-01",
        "description": "Edge case item",
        "confidence": 0.8,
    }
    mock_response = _make_genai_response(gemini_payload)

    with _patch_genai(mock_response):
        result = extract_invoice_data(exact_size_pdf, "borderline.pdf")

    assert result["is_invoice"] is True


# ---------------------------------------------------------------------------
# Low confidence — needs_review flag
# ---------------------------------------------------------------------------


def test_low_confidence_adds_needs_review_flag() -> None:
    """Confidence below 0.5 must add needs_review=True to the result."""
    gemini_payload = {
        "is_invoice": True,
        "vendor_name": "Unknown Vendor",
        "invoice_number": None,
        "amount": None,
        "currency": "USD",
        "invoice_date": None,
        "description": "Unclear document",
        "confidence": 0.3,
    }
    mock_response = _make_genai_response(gemini_payload)

    with _patch_genai(mock_response):
        result = extract_invoice_data(MINIMAL_PDF, "blurry_scan.pdf")

    assert result["is_invoice"] is True
    assert result["needs_review"] is True


def test_confidence_exactly_0_5_does_not_add_needs_review() -> None:
    """Confidence at exactly 0.5 should NOT trigger needs_review (threshold is strict < 0.5)."""
    gemini_payload = {
        "is_invoice": True,
        "vendor_name": "Borderline Vendor",
        "invoice_number": "INV-050",
        "amount": 200.0,
        "currency": "MXN",
        "invoice_date": "2024-03-10",
        "description": "Medium confidence invoice",
        "confidence": 0.5,
    }
    mock_response = _make_genai_response(gemini_payload)

    with _patch_genai(mock_response):
        result = extract_invoice_data(MINIMAL_PDF, "medium_confidence.pdf")

    assert "needs_review" not in result


# ---------------------------------------------------------------------------
# Malformed JSON from model
# ---------------------------------------------------------------------------


def test_malformed_json_returns_error_dict() -> None:
    """When the model returns invalid JSON, return a malformed_response error dict."""
    mock_response = MagicMock()
    mock_response.text = "This is not JSON at all { broken"

    with _patch_genai(mock_response):
        result = extract_invoice_data(MINIMAL_PDF, "weird_response.pdf")

    assert result["is_invoice"] is False
    assert result["error"] == "malformed_response"


def test_json_non_dict_returns_error_dict() -> None:
    """When the model returns valid JSON but not an object (e.g. a list), return error."""
    mock_response = MagicMock()
    mock_response.text = json.dumps(["vendor", "amount"])  # JSON array, not object

    with _patch_genai(mock_response):
        result = extract_invoice_data(MINIMAL_PDF, "array_response.pdf")

    assert result["is_invoice"] is False
    assert result["error"] == "malformed_response"


# ---------------------------------------------------------------------------
# API error handling
# ---------------------------------------------------------------------------


def test_api_exception_returns_error_dict() -> None:
    """When the Gemini API raises an exception, return an api_error dict without re-raising."""
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = RuntimeError("network timeout")

    with patch("services.extraction.genai.Client", return_value=mock_client):
        result = extract_invoice_data(MINIMAL_PDF, "timeout.pdf")

    assert result["is_invoice"] is False
    assert result["error"] == "api_error"

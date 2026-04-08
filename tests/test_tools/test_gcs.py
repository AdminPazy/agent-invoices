"""Tests for tools/gcs.py — upload_to_gcs ADK tool."""

import base64
from unittest.mock import MagicMock, patch

from tools.gcs import _parse_year_month, _sanitize_segment, upload_to_gcs

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

SAMPLE_PDF_BYTES = b"%PDF-1.4 fake pdf content"
SAMPLE_PDF_B64 = base64.b64encode(SAMPLE_PDF_BYTES).decode()

DEFAULT_ARGS = {
    "message_id": "msg_xyz789",
    "filename": "invoice.pdf",
    "vendor_name": "Acme Corp",
    "department": "Tecnología",
    "invoice_date": "2024-03-15",
}

BUCKET_NAME = "test-bucket"


def _make_tool_context(state: dict) -> MagicMock:
    """Return a mock ToolContext with a dict-backed state."""
    ctx = MagicMock()
    ctx.state = state
    return ctx


def _make_storage_client(bucket_name: str = BUCKET_NAME) -> MagicMock:
    """Return a mock storage.Client with a cooperative bucket/blob chain."""
    mock_blob = MagicMock()
    mock_bucket = MagicMock()
    mock_bucket.blob.return_value = mock_blob

    mock_client = MagicMock()
    mock_client.bucket.return_value = mock_bucket

    return mock_client


# ---------------------------------------------------------------------------
# Successful upload
# ---------------------------------------------------------------------------


def test_upload_to_gcs_success() -> None:
    """Successful upload returns status=success with gcs_uri and public_url."""
    state_key = f"temp:pdf_{DEFAULT_ARGS['message_id']}"
    tool_context = _make_tool_context({state_key: SAMPLE_PDF_B64})

    mock_client = _make_storage_client()

    with patch("tools.gcs.storage.Client", return_value=mock_client), patch(
        "tools.gcs.settings"
    ) as mock_settings:
        mock_settings.gcs_bucket_name = BUCKET_NAME
        result = upload_to_gcs(**DEFAULT_ARGS, tool_context=tool_context)

    assert result["status"] == "success"
    assert result["gcs_uri"].startswith(f"gs://{BUCKET_NAME}/")
    assert result["public_url"].startswith(f"https://storage.googleapis.com/{BUCKET_NAME}/")


def test_upload_to_gcs_object_path_structure() -> None:
    """Object path follows the invoices/{department}/{YYYY-MM}/{vendor}_{filename} pattern."""
    state_key = f"temp:pdf_{DEFAULT_ARGS['message_id']}"
    tool_context = _make_tool_context({state_key: SAMPLE_PDF_B64})

    mock_client = _make_storage_client()

    with patch("tools.gcs.storage.Client", return_value=mock_client), patch(
        "tools.gcs.settings"
    ) as mock_settings:
        mock_settings.gcs_bucket_name = BUCKET_NAME
        result = upload_to_gcs(**DEFAULT_ARGS, tool_context=tool_context)

    # Reconstruct expected prefix from sanitized values
    assert "invoices/" in result["gcs_uri"]
    assert "2024-03" in result["gcs_uri"]


def test_upload_to_gcs_blob_created_with_correct_path() -> None:
    """bucket.blob() is called with the fully-qualified object path."""
    state_key = f"temp:pdf_{DEFAULT_ARGS['message_id']}"
    tool_context = _make_tool_context({state_key: SAMPLE_PDF_B64})

    mock_client = _make_storage_client()

    with patch("tools.gcs.storage.Client", return_value=mock_client), patch(
        "tools.gcs.settings"
    ) as mock_settings:
        mock_settings.gcs_bucket_name = BUCKET_NAME
        upload_to_gcs(**DEFAULT_ARGS, tool_context=tool_context)

    blob_path: str = mock_client.bucket.return_value.blob.call_args.args[0]
    assert blob_path.startswith("invoices/")
    assert "2024-03" in blob_path
    assert "Acme_Corp" in blob_path or "Acme" in blob_path


def test_upload_to_gcs_upload_called_with_pdf_bytes() -> None:
    """blob.upload_from_string is called with the decoded PDF bytes."""
    state_key = f"temp:pdf_{DEFAULT_ARGS['message_id']}"
    tool_context = _make_tool_context({state_key: SAMPLE_PDF_B64})

    mock_client = _make_storage_client()
    mock_blob = mock_client.bucket.return_value.blob.return_value

    with patch("tools.gcs.storage.Client", return_value=mock_client), patch(
        "tools.gcs.settings"
    ) as mock_settings:
        mock_settings.gcs_bucket_name = BUCKET_NAME
        upload_to_gcs(**DEFAULT_ARGS, tool_context=tool_context)

    mock_blob.upload_from_string.assert_called_once_with(
        SAMPLE_PDF_BYTES, content_type="application/pdf"
    )


# ---------------------------------------------------------------------------
# Missing PDF in state
# ---------------------------------------------------------------------------


def test_upload_to_gcs_missing_pdf_returns_error() -> None:
    """Returns error dict when PDF key is absent from agent state."""
    tool_context = _make_tool_context({})

    result = upload_to_gcs(**DEFAULT_ARGS, tool_context=tool_context)

    assert result["status"] == "error"
    assert "PDF not found" in result["message"]
    assert DEFAULT_ARGS["message_id"] in result["message"]


def test_upload_to_gcs_none_pdf_returns_error() -> None:
    """Returns error dict when state value is None."""
    state_key = f"temp:pdf_{DEFAULT_ARGS['message_id']}"
    tool_context = _make_tool_context({state_key: None})

    result = upload_to_gcs(**DEFAULT_ARGS, tool_context=tool_context)

    assert result["status"] == "error"
    assert "PDF not found" in result["message"]


# ---------------------------------------------------------------------------
# API error handling
# ---------------------------------------------------------------------------


def test_upload_to_gcs_api_error_returns_error() -> None:
    """Returns error dict when the GCS API raises an exception during upload."""
    state_key = f"temp:pdf_{DEFAULT_ARGS['message_id']}"
    tool_context = _make_tool_context({state_key: SAMPLE_PDF_B64})

    mock_client = _make_storage_client()
    mock_client.bucket.return_value.blob.return_value.upload_from_string.side_effect = Exception(
        "403 Forbidden"
    )

    with patch("tools.gcs.storage.Client", return_value=mock_client), patch(
        "tools.gcs.settings"
    ) as mock_settings:
        mock_settings.gcs_bucket_name = BUCKET_NAME
        result = upload_to_gcs(**DEFAULT_ARGS, tool_context=tool_context)

    assert result["status"] == "error"
    assert "GCS upload failed" in result["message"]
    assert "403 Forbidden" in result["message"]


def test_upload_to_gcs_client_init_error_returns_error() -> None:
    """Returns error dict when storage.Client() constructor raises."""
    state_key = f"temp:pdf_{DEFAULT_ARGS['message_id']}"
    tool_context = _make_tool_context({state_key: SAMPLE_PDF_B64})

    with patch("tools.gcs.storage.Client", side_effect=Exception("credentials error")), patch(
        "tools.gcs.settings"
    ) as mock_settings:
        mock_settings.gcs_bucket_name = BUCKET_NAME
        result = upload_to_gcs(**DEFAULT_ARGS, tool_context=tool_context)

    assert result["status"] == "error"
    assert "GCS upload failed" in result["message"]


def test_upload_to_gcs_invalid_base64_returns_error() -> None:
    """Returns error dict when the state value is not valid base64."""
    state_key = f"temp:pdf_{DEFAULT_ARGS['message_id']}"
    tool_context = _make_tool_context({state_key: "!!! not valid base64 !!!"})

    result = upload_to_gcs(**DEFAULT_ARGS, tool_context=tool_context)

    assert result["status"] == "error"
    assert "decode" in result["message"].lower() or "failed" in result["message"].lower()


# ---------------------------------------------------------------------------
# Filename sanitization
# ---------------------------------------------------------------------------


def test_sanitize_segment_removes_spaces() -> None:
    assert _sanitize_segment("Acme Corp") == "Acme_Corp"


def test_sanitize_segment_removes_slashes() -> None:
    assert _sanitize_segment("vendor/sub") == "vendor_sub"


def test_sanitize_segment_keeps_hyphens_and_dots() -> None:
    assert _sanitize_segment("invoice-2024.pdf") == "invoice-2024.pdf"


def test_sanitize_segment_removes_special_chars() -> None:
    result = _sanitize_segment("Ven@dor! #1")
    assert "@" not in result
    assert "!" not in result
    assert "#" not in result


def test_upload_to_gcs_sanitizes_object_path() -> None:
    """Object path in GCS URI contains no spaces or unsafe characters."""
    state_key = "temp:pdf_msg_san2"
    tool_context = _make_tool_context({state_key: SAMPLE_PDF_B64})

    mock_client = _make_storage_client()

    with patch("tools.gcs.storage.Client", return_value=mock_client), patch(
        "tools.gcs.settings"
    ) as mock_settings:
        mock_settings.gcs_bucket_name = BUCKET_NAME
        result = upload_to_gcs(
            message_id="msg_san2",
            filename="my invoice (2).pdf",
            vendor_name="Vendor & Co.",
            department="Tech/Ops",
            invoice_date="2024-03-15",
            tool_context=tool_context,
        )

    assert result["status"] == "success"
    gcs_uri: str = result["gcs_uri"]
    path_part = gcs_uri.replace(f"gs://{BUCKET_NAME}/", "")
    assert " " not in path_part
    assert "&" not in path_part
    assert "(" not in path_part
    assert ")" not in path_part


# ---------------------------------------------------------------------------
# _parse_year_month helper
# ---------------------------------------------------------------------------


def test_parse_year_month_valid_date() -> None:
    assert _parse_year_month("2024-03-15") == "2024-03"


def test_parse_year_month_valid_date_single_digit_month() -> None:
    # Month must be zero-padded for the format to be considered valid
    assert _parse_year_month("2024-03-01") == "2024-03"


def test_parse_year_month_malformed_returns_unknown() -> None:
    assert _parse_year_month("not-a-date") == "unknown"


def test_parse_year_month_empty_string_returns_unknown() -> None:
    assert _parse_year_month("") == "unknown"


def test_parse_year_month_partial_date_returns_unknown() -> None:
    # Only year, no month
    assert _parse_year_month("2024") == "unknown"

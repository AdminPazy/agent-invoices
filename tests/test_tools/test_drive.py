"""Tests for tools/drive.py — upload_to_drive ADK tool."""

import base64
from unittest.mock import MagicMock, patch

from tools.drive import _sanitize_name, upload_to_drive

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

SAMPLE_PDF_BYTES = b"%PDF-1.4 fake pdf content"
SAMPLE_PDF_B64 = base64.b64encode(SAMPLE_PDF_BYTES).decode()

DEFAULT_ARGS = {
    "message_id": "msg_abc123",
    "filename": "invoice.pdf",
    "vendor_name": "Acme Corp",
    "department": "Tecnología",
    "invoice_date": "2024-03-15",
}


def _make_tool_context(state: dict) -> MagicMock:
    """Return a mock ToolContext with a dict-backed state."""
    ctx = MagicMock()
    ctx.state = state
    return ctx


# ---------------------------------------------------------------------------
# Successful upload
# ---------------------------------------------------------------------------


def test_upload_to_drive_success() -> None:
    """Successful upload returns status=success with file_id and web_view_link."""
    state_key = f"temp:pdf_{DEFAULT_ARGS['message_id']}"
    tool_context = _make_tool_context({state_key: SAMPLE_PDF_B64})

    mock_file = {"id": "drive-file-id-999", "webViewLink": "https://drive.google.com/file/d/999"}
    mock_service = MagicMock()
    mock_service.files().create().execute.return_value = mock_file

    with patch("tools.drive.get_drive_service", return_value=mock_service):
        result = upload_to_drive(**DEFAULT_ARGS, tool_context=tool_context)

    assert result["status"] == "success"
    assert result["file_id"] == "drive-file-id-999"
    assert result["web_view_link"] == "https://drive.google.com/file/d/999"


def test_upload_to_drive_calls_correct_folder() -> None:
    """Drive files.create is called with the department subfolder ID as parent."""
    state_key = f"temp:pdf_{DEFAULT_ARGS['message_id']}"
    tool_context = _make_tool_context({state_key: SAMPLE_PDF_B64})

    mock_file = {"id": "file-id", "webViewLink": "https://drive.google.com/file/d/1"}
    mock_service = MagicMock()
    mock_service.files().create().execute.return_value = mock_file

    with (
        patch("tools.drive.get_drive_service", return_value=mock_service),
        patch("tools.drive._get_or_create_subfolder", return_value="dept-subfolder-id"),
        patch("tools.drive.settings") as mock_settings,
    ):
        mock_settings.drive_folder_id = "expected-folder-id"
        upload_to_drive(**DEFAULT_ARGS, tool_context=tool_context)

    call_kwargs = mock_service.files().create.call_args
    body = call_kwargs.kwargs.get("body") or call_kwargs.args[0]
    assert body["parents"] == ["dept-subfolder-id"]


# ---------------------------------------------------------------------------
# Missing PDF in state
# ---------------------------------------------------------------------------


def test_upload_to_drive_missing_pdf_returns_error() -> None:
    """Returns error dict when PDF key is absent from agent state."""
    tool_context = _make_tool_context({})  # empty state

    result = upload_to_drive(**DEFAULT_ARGS, tool_context=tool_context)

    assert result["status"] == "error"
    assert "PDF not found" in result["message"]
    assert DEFAULT_ARGS["message_id"] in result["message"]


def test_upload_to_drive_none_pdf_returns_error() -> None:
    """Returns error dict when state value is None."""
    state_key = f"temp:pdf_{DEFAULT_ARGS['message_id']}"
    tool_context = _make_tool_context({state_key: None})

    result = upload_to_drive(**DEFAULT_ARGS, tool_context=tool_context)

    assert result["status"] == "error"
    assert "PDF not found" in result["message"]


# ---------------------------------------------------------------------------
# API error handling
# ---------------------------------------------------------------------------


def test_upload_to_drive_api_error_returns_error() -> None:
    """Returns error dict when the Drive API raises an exception."""
    state_key = f"temp:pdf_{DEFAULT_ARGS['message_id']}"
    tool_context = _make_tool_context({state_key: SAMPLE_PDF_B64})

    mock_service = MagicMock()
    mock_service.files().create().execute.side_effect = Exception("API quota exceeded")

    with patch("tools.drive.get_drive_service", return_value=mock_service):
        result = upload_to_drive(**DEFAULT_ARGS, tool_context=tool_context)

    assert result["status"] == "error"
    assert "Drive upload failed" in result["message"]
    assert "API quota exceeded" in result["message"]


def test_upload_to_drive_invalid_base64_returns_error() -> None:
    """Returns error dict when the state value is not valid base64."""
    state_key = f"temp:pdf_{DEFAULT_ARGS['message_id']}"
    tool_context = _make_tool_context({state_key: "!!! not valid base64 !!!"})

    result = upload_to_drive(**DEFAULT_ARGS, tool_context=tool_context)

    assert result["status"] == "error"
    assert "decode" in result["message"].lower() or "failed" in result["message"].lower()


def test_upload_to_drive_get_service_error_returns_error() -> None:
    """Returns error dict when get_drive_service itself raises."""
    state_key = f"temp:pdf_{DEFAULT_ARGS['message_id']}"
    tool_context = _make_tool_context({state_key: SAMPLE_PDF_B64})

    with patch("tools.drive.get_drive_service", side_effect=FileNotFoundError("creds not found")):
        result = upload_to_drive(**DEFAULT_ARGS, tool_context=tool_context)

    assert result["status"] == "error"
    assert "Drive upload failed" in result["message"]


# ---------------------------------------------------------------------------
# Filename sanitization
# ---------------------------------------------------------------------------


def test_sanitize_name_removes_spaces() -> None:
    assert _sanitize_name("Acme Corp") == "Acme_Corp"


def test_sanitize_name_removes_slashes() -> None:
    assert _sanitize_name("vendor/name") == "vendor_name"


def test_sanitize_name_keeps_hyphens_and_dots() -> None:
    assert _sanitize_name("invoice-2024.pdf") == "invoice-2024.pdf"


def test_sanitize_name_removes_special_chars() -> None:
    result = _sanitize_name("Ven@dor! #1")
    assert "@" not in result
    assert "!" not in result
    assert "#" not in result


def test_upload_to_drive_sanitizes_filename_in_drive_name() -> None:
    """The uploaded Drive filename contains sanitized date, vendor, and filename."""
    state_key = "temp:pdf_msg_san"
    tool_context = _make_tool_context({state_key: SAMPLE_PDF_B64})

    mock_file = {"id": "file-san", "webViewLink": "https://drive.google.com/file/d/san"}
    mock_service = MagicMock()
    mock_service.files().create().execute.return_value = mock_file

    with patch("tools.drive.get_drive_service", return_value=mock_service):
        result = upload_to_drive(
            message_id="msg_san",
            filename="my invoice (copy).pdf",
            vendor_name="Vendor/Name & Co.",
            department="Marketing",
            invoice_date="2024-03-15",
            tool_context=tool_context,
        )

    assert result["status"] == "success"
    call_kwargs = mock_service.files().create.call_args
    body = call_kwargs.kwargs.get("body") or call_kwargs.args[0]
    drive_name: str = body["name"]

    # Spaces and special chars must be replaced with underscores
    assert " " not in drive_name
    assert "/" not in drive_name
    assert "&" not in drive_name
    assert "(" not in drive_name
    assert ")" not in drive_name
    # Structure: YYYY_MM_DD_vendor.pdf (no original filename)
    assert drive_name.startswith("2024_03_15_")

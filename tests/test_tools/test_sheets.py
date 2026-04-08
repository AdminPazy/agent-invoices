"""Tests for tools/sheets.py."""

from unittest.mock import MagicMock, patch

from tools.sheets import _parse_row_number, log_to_sheet

# ---------------------------------------------------------------------------
# Fixtures / constants
# ---------------------------------------------------------------------------

_SPREADSHEET_ID = "test-sheet-id"

_VALID_ARGS = {
    "invoice_date": "2026-03-15",
    "vendor_name": "Acme Corp",
    "amount": "1250.00",
    "currency": "USD",
    "department": "Tecnología",
    "source_mailbox": "billing@example.com",
    "drive_link": "https://drive.google.com/file/d/abc123/view",
    "invoice_number": "INV-2026-001",
    "message_id": "msg-abc123",
}


def _make_tool_context() -> MagicMock:
    ctx = MagicMock()
    ctx.state = {}
    return ctx


def _make_append_response(updated_range: str = "Sheet1!A2:I2") -> dict:
    return {"updates": {"updatedRange": updated_range, "updatedRows": 1}}


# ---------------------------------------------------------------------------
# Success cases
# ---------------------------------------------------------------------------


class TestLogToSheetSuccess:
    @patch("tools.sheets.get_sheets_service")
    def test_returns_success_status(self, mock_get_service: MagicMock) -> None:
        """Successful append returns a dict with status 'success'."""
        _setup_mock_sheets(mock_get_service)
        ctx = _make_tool_context()

        result = log_to_sheet(**_VALID_ARGS, tool_context=ctx)

        assert result["status"] == "success"

    @patch("tools.sheets.get_sheets_service")
    def test_returns_spreadsheet_id(self, mock_get_service: MagicMock) -> None:
        """Result contains the spreadsheet ID from settings."""
        _setup_mock_sheets(mock_get_service)
        ctx = _make_tool_context()

        result = log_to_sheet(**_VALID_ARGS, tool_context=ctx)

        assert result["spreadsheet_id"] == _SPREADSHEET_ID

    @patch("tools.sheets.get_sheets_service")
    def test_returns_correct_row_number(self, mock_get_service: MagicMock) -> None:
        """Row number is correctly parsed from the updatedRange response."""
        _setup_mock_sheets(mock_get_service, updated_range="Sheet1!A5:I5")
        ctx = _make_tool_context()

        result = log_to_sheet(**_VALID_ARGS, tool_context=ctx)

        assert result["row_number"] == 5

    @patch("tools.sheets.get_sheets_service")
    def test_calls_append_with_correct_spreadsheet_id(
        self, mock_get_service: MagicMock
    ) -> None:
        """spreadsheets().values().append() is called with the configured spreadsheet ID."""
        mock_sheets = _setup_mock_sheets(mock_get_service)
        ctx = _make_tool_context()

        log_to_sheet(**_VALID_ARGS, tool_context=ctx)

        call_kwargs = mock_sheets.spreadsheets().values().append.call_args.kwargs
        assert call_kwargs["spreadsheetId"] == _SPREADSHEET_ID

    @patch("tools.sheets.get_sheets_service")
    def test_row_data_matches_expected_columns(self, mock_get_service: MagicMock) -> None:
        """The appended row contains all expected fields in the correct column order."""
        mock_sheets = _setup_mock_sheets(mock_get_service)
        ctx = _make_tool_context()

        log_to_sheet(**_VALID_ARGS, tool_context=ctx)

        call_kwargs = mock_sheets.spreadsheets().values().append.call_args.kwargs
        row: list = call_kwargs["body"]["values"][0]

        # Columns: invoice_date, vendor_name, invoice_number, amount, currency,
        #          department, source_mailbox, drive_link, processed_at (ISO timestamp)
        assert row[0] == _VALID_ARGS["invoice_date"]
        assert row[1] == _VALID_ARGS["vendor_name"]
        assert row[2] == _VALID_ARGS["invoice_number"]
        assert row[3] == _VALID_ARGS["amount"]
        assert row[4] == _VALID_ARGS["currency"]
        assert row[5] == _VALID_ARGS["department"]
        assert row[6] == _VALID_ARGS["source_mailbox"]
        assert row[7] == _VALID_ARGS["drive_link"]
        # processed_at is an ISO timestamp
        assert "T" in row[8] and "+" in row[8]
        # message_id is the last column
        assert row[9] == _VALID_ARGS["message_id"]

    @patch("tools.sheets.get_sheets_service")
    def test_row_has_ten_columns(self, mock_get_service: MagicMock) -> None:
        """Exactly ten columns are written per invoice row."""
        mock_sheets = _setup_mock_sheets(mock_get_service)
        ctx = _make_tool_context()

        log_to_sheet(**_VALID_ARGS, tool_context=ctx)

        call_kwargs = mock_sheets.spreadsheets().values().append.call_args.kwargs
        row: list = call_kwargs["body"]["values"][0]
        assert len(row) == 10

    @patch("tools.sheets.get_sheets_service")
    def test_uses_user_entered_value_input_option(self, mock_get_service: MagicMock) -> None:
        """valueInputOption is set to USER_ENTERED so Sheets parses dates and numbers."""
        mock_sheets = _setup_mock_sheets(mock_get_service)
        ctx = _make_tool_context()

        log_to_sheet(**_VALID_ARGS, tool_context=ctx)

        call_kwargs = mock_sheets.spreadsheets().values().append.call_args.kwargs
        assert call_kwargs["valueInputOption"] == "USER_ENTERED"


# ---------------------------------------------------------------------------
# Error cases
# ---------------------------------------------------------------------------


class TestLogToSheetError:
    @patch("tools.sheets.get_sheets_service")
    def test_sheets_api_error_returns_error_status(self, mock_get_service: MagicMock) -> None:
        """When the Sheets API raises, the tool returns status 'error'."""
        mock_get_service.side_effect = RuntimeError("Sheets API unavailable")
        ctx = _make_tool_context()

        result = log_to_sheet(**_VALID_ARGS, tool_context=ctx)

        assert result["status"] == "error"

    @patch("tools.sheets.get_sheets_service")
    def test_error_result_contains_message_key(self, mock_get_service: MagicMock) -> None:
        """Error result always includes a 'message' key with the error text."""
        mock_get_service.side_effect = RuntimeError("Quota exceeded")
        ctx = _make_tool_context()

        result = log_to_sheet(**_VALID_ARGS, tool_context=ctx)

        assert "message" in result
        assert "Quota exceeded" in result["message"]

    @patch("tools.sheets.get_sheets_service")
    def test_append_execute_failure_returns_error(self, mock_get_service: MagicMock) -> None:
        """When .execute() raises during append, the tool catches and returns error."""
        mock_sheets = MagicMock()
        mock_get_service.return_value = mock_sheets
        mock_sheets.spreadsheets().values().append().execute.side_effect = Exception(
            "Network error"
        )
        ctx = _make_tool_context()

        result = log_to_sheet(**_VALID_ARGS, tool_context=ctx)

        assert result["status"] == "error"

    @patch("tools.sheets.get_sheets_service")
    def test_error_result_has_no_row_number(self, mock_get_service: MagicMock) -> None:
        """Error result does not include 'row_number' — callers must check 'status' first."""
        mock_get_service.side_effect = ValueError("Bad credentials")
        ctx = _make_tool_context()

        result = log_to_sheet(**_VALID_ARGS, tool_context=ctx)

        assert "row_number" not in result


# ---------------------------------------------------------------------------
# Unit tests for internal helper
# ---------------------------------------------------------------------------


class TestParseRowNumber:
    def test_standard_range(self) -> None:
        assert _parse_row_number("Sheet1!A10:I10") == 10

    def test_single_digit_row(self) -> None:
        assert _parse_row_number("Sheet1!A2:I2") == 2

    def test_large_row_number(self) -> None:
        assert _parse_row_number("Sheet1!A1042:I1042") == 1042

    def test_empty_string_returns_zero(self) -> None:
        assert _parse_row_number("") == 0

    def test_no_exclamation_mark(self) -> None:
        # Falls back gracefully — takes the last segment after split on "!"
        assert _parse_row_number("A5:I5") == 5

    def test_range_without_colon(self) -> None:
        assert _parse_row_number("Sheet1!A7") == 7


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


def _setup_mock_sheets(
    mock_get_service: MagicMock,
    updated_range: str = "Sheet1!A2:I2",
) -> MagicMock:
    """Configure mock Sheets service with a realistic append response.

    Args:
        mock_get_service: The patched get_sheets_service mock.
        updated_range: The updatedRange value to include in the mock response.

    Returns:
        The configured mock Sheets service resource.
    """
    mock_sheets = MagicMock()
    mock_get_service.return_value = mock_sheets

    mock_sheets.spreadsheets().values().append().execute.return_value = (
        _make_append_response(updated_range)
    )

    return mock_sheets

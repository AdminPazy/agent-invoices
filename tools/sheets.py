"""ADK tool for logging invoice data to a Google Sheet."""

import logging
from datetime import UTC, datetime

from google.adk.tools import ToolContext

from config import settings
from services.google_auth import get_sheets_service

logger = logging.getLogger(__name__)

# Sheet range to append to — no tab name prefix so it uses the first tab
# regardless of its locale-specific name (e.g. "Hoja 1" in Spanish).
_SHEET_RANGE = "A:J"
_VALUE_INPUT_OPTION = "USER_ENTERED"


def log_to_sheet(
    invoice_date: str,
    vendor_name: str,
    amount: str,
    currency: str,
    department: str,
    source_mailbox: str,
    drive_link: str,
    invoice_number: str,
    message_id: str,
    tool_context: ToolContext,
) -> dict:
    """Append a row with invoice metadata to the configured Google Sheet.

    Adds one row per invoice with date, vendor, number, amount, currency,
    department, source mailbox, Drive link, processed timestamp, and message ID.
    The row is appended after the last existing row in Sheet1.

    Args:
        invoice_date: The date printed on the invoice (e.g. "2026-03-15").
        vendor_name: The name of the vendor that issued the invoice.
        amount: The numeric invoice amount as a string (e.g. "1250.00").
        currency: The ISO 4217 currency code (e.g. "USD", "MXN").
        department: The department to which the invoice has been classified.
        source_mailbox: The mailbox email address that received the invoice.
        drive_link: The Google Drive shareable URL for the uploaded PDF.
        invoice_number: The invoice reference number from the document.
        message_id: The Gmail message ID for traceability.
        tool_context: ADK tool context providing access to shared agent state.

    Returns:
        A dict with keys:
        - "status": "success" or "error"
        - "row_number": 1-based row index of the appended row (on success)
        - "spreadsheet_id": ID of the target spreadsheet (on success)
        - "message": human-readable error description (on error)
    """
    try:
        sheets = get_sheets_service()

        processed_at = datetime.now(tz=UTC).isoformat()

        row_values = [
            invoice_date,
            vendor_name,
            invoice_number,
            amount,
            currency,
            department,
            source_mailbox,
            drive_link,
            processed_at,
            message_id,
        ]

        response = (
            sheets.spreadsheets()
            .values()
            .append(
                spreadsheetId=settings.sheets_spreadsheet_id,
                range=_SHEET_RANGE,
                valueInputOption=_VALUE_INPUT_OPTION,
                body={"values": [row_values]},
            )
            .execute()
        )

        updated_range: str = (
            response.get("updates", {}).get("updatedRange", "")
        )
        row_number = _parse_row_number(updated_range)

        logger.info(
            "Invoice row appended to Google Sheet",
            extra={
                "spreadsheet_id": settings.sheets_spreadsheet_id,
                "row_number": row_number,
                "vendor_name": vendor_name,
                "department": department,
            },
        )

        return {
            "status": "success",
            "row_number": row_number,
            "spreadsheet_id": settings.sheets_spreadsheet_id,
        }

    except Exception as exc:
        logger.error(
            "Failed to append invoice row to Google Sheet",
            extra={
                "spreadsheet_id": settings.sheets_spreadsheet_id,
                "vendor_name": vendor_name,
                "error": str(exc),
            },
        )
        return {"status": "error", "message": str(exc)}


def _parse_row_number(updated_range: str) -> int:
    """Extract the row number from a Sheets API updatedRange string.

    The Sheets API returns ranges like "Sheet1!A10:I10". This function parses
    the trailing row index from that string.

    Args:
        updated_range: The updatedRange value from the Sheets API append response
            (e.g. "Sheet1!A10:I10").

    Returns:
        The 1-based row number, or 0 if the range cannot be parsed.
    """
    if not updated_range:
        return 0
    try:
        # Format: "Sheet1!A10:I10" — take the part after "!" then strip letters.
        cell_ref = updated_range.split("!")[-1]
        # Take the first cell reference before the colon.
        first_cell = cell_ref.split(":")[0]
        row_str = "".join(ch for ch in first_cell if ch.isdigit())
        return int(row_str) if row_str else 0
    except (ValueError, IndexError):
        return 0

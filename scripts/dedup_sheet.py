"""One-time script: remove duplicate rows from the invoices Google Sheet.

Duplicates are identified by (vendor_name, invoice_number, invoice_date, amount)
— columns B, C, A, D (indices 1, 2, 0, 3). The first occurrence is kept.

Usage:
    source .venv/bin/activate
    python -m scripts.dedup_sheet          # dry-run (default)
    python -m scripts.dedup_sheet --apply  # actually delete rows
"""

import argparse
import logging

from config import settings
from services.google_auth import get_sheets_service

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

# Columns: A=date, B=vendor, C=invoice_number, D=amount, E=currency,
#           F=department, G=mailbox, H=drive_link, I=processed_at, J=message_id
_DEDUP_COLUMNS = (0, 1, 2, 3)  # date, vendor, invoice_number, amount


def _build_key(row: list[str]) -> str:
    """Build a dedup key from a Sheet row."""
    parts = []
    for idx in _DEDUP_COLUMNS:
        val = row[idx].strip().lower() if idx < len(row) else ""
        parts.append(val)
    return "|".join(parts)


def run(*, apply: bool) -> None:
    sheets = get_sheets_service()
    spreadsheet_id = settings.sheets_spreadsheet_id

    # Read all data
    result = (
        sheets.spreadsheets()
        .values()
        .get(spreadsheetId=spreadsheet_id, range="A:J")
        .execute()
    )
    rows: list[list[str]] = result.get("values", [])

    if len(rows) <= 1:
        logger.info("Sheet has %d rows (header only or empty). Nothing to do.", len(rows))
        return

    data_rows = rows[1:]

    # Find duplicates — track first occurrence, collect duplicate row indices
    seen: dict[str, int] = {}
    duplicate_indices: list[int] = []  # 0-based indices within data_rows

    for i, row in enumerate(data_rows):
        key = _build_key(row)
        if key in seen:
            duplicate_indices.append(i)
            logger.info(
                "  DUPLICATE row %d: %s (first seen at row %d)",
                i + 2,  # +2: 1-based + header
                key,
                seen[key] + 2,
            )
        else:
            seen[key] = i

    if not duplicate_indices:
        logger.info("No duplicates found in %d data rows.", len(data_rows))
        return

    logger.info(
        "Found %d duplicate rows out of %d total data rows.",
        len(duplicate_indices),
        len(data_rows),
    )

    if not apply:
        logger.info("Dry-run mode. Re-run with --apply to delete duplicates.")
        return

    # Delete rows from bottom to top so indices don't shift
    sheet_id = _get_sheet_id(sheets, spreadsheet_id)
    requests = []
    for idx in sorted(duplicate_indices, reverse=True):
        sheet_row = idx + 1  # +1 for header (0-based sheet row index)
        requests.append({
            "deleteDimension": {
                "range": {
                    "sheetId": sheet_id,
                    "dimension": "ROWS",
                    "startIndex": sheet_row,
                    "endIndex": sheet_row + 1,
                }
            }
        })

    sheets.spreadsheets().batchUpdate(
        spreadsheetId=spreadsheet_id,
        body={"requests": requests},
    ).execute()

    logger.info("Deleted %d duplicate rows.", len(duplicate_indices))


def _get_sheet_id(sheets_service: object, spreadsheet_id: str) -> int:
    """Get the sheetId of the first sheet in the spreadsheet."""
    meta = sheets_service.spreadsheets().get(  # type: ignore[union-attr]
        spreadsheetId=spreadsheet_id,
        fields="sheets.properties.sheetId",
    ).execute()
    return meta["sheets"][0]["properties"]["sheetId"]


def main() -> None:
    parser = argparse.ArgumentParser(description="Remove duplicate rows from invoices Sheet.")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Actually delete duplicate rows. Without this flag, runs in dry-run mode.",
    )
    args = parser.parse_args()
    run(apply=args.apply)


if __name__ == "__main__":
    main()

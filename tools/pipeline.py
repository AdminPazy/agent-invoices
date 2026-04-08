"""Batch invoice processing pipeline: classify, filter, upload, and log without LLM round-trips."""

import logging
from typing import Any

from google.adk.tools import ToolContext

from services.state import StateManager
from tools.classifier import classify_department
from tools.drive import upload_to_drive
from tools.filters import should_skip_invoice
from tools.gcs import upload_to_gcs
from tools.sheets import log_to_sheet

logger = logging.getLogger(__name__)

_state_manager = StateManager()


def _is_valid_amount(amount: Any) -> bool:
    """Return True if amount is a positive number."""
    if amount is None:
        return False
    try:
        return float(amount) > 0
    except (ValueError, TypeError):
        return False


def _build_dedup_key(vendor: str, invoice_number: str, invoice_date: str, amount: str) -> str:
    """Build a content-based dedup key for invoice-level deduplication."""
    return (
        f"{vendor.strip().lower()}|"
        f"{(invoice_number or '').strip().lower()}|"
        f"{(invoice_date or '').strip()}|"
        f"{amount.strip()}"
    )


def process_invoices(
    invoices_json: str,
    tool_context: ToolContext,
) -> dict[str, Any]:
    """Process a batch of invoices through the full pipeline: filter, classify, upload, log.

    This tool replaces the per-invoice LLM loop. It takes the raw JSON list of invoices
    returned by scan_mailboxes and processes each one deterministically:
      1. Check funeral/skip filter
      2. Classify department (rule-based + LLM fallback)
      3. Upload PDF to Google Drive
      4. Upload PDF to Google Cloud Storage
      5. Log row to Google Sheet

    Args:
        invoices_json: JSON string of the invoices_found list from scan_mailboxes.

    Returns:
        A summary dict with processed count, skipped count, errors, and department breakdown.
    """
    import json

    try:
        invoices: list[dict[str, Any]] = json.loads(invoices_json)
    except (json.JSONDecodeError, TypeError):
        logger.error("Failed to parse invoices_json")
        return {"status": "error", "detail": "Invalid invoices_json"}

    processed = 0
    skipped = 0
    skipped_no_amount = 0
    skipped_duplicate = 0
    errored = 0
    dept_counts: dict[str, int] = {}
    errors: list[dict[str, str]] = []

    for inv in invoices:
        vendor = inv.get("vendor_name", "")
        description = inv.get("description", "")
        mailbox = inv.get("mailbox", "")
        message_id = inv.get("message_id", "")
        amount = inv.get("amount")
        amount_str = str(amount) if amount is not None else "0"

        try:
            # Step 1: Filter
            skip_result = should_skip_invoice(
                vendor_name=vendor,
                description=description,
                source_mailbox=mailbox,
                tool_context=tool_context,
            )
            if skip_result.get("skip"):
                logger.info("Skipped invoice from %s: %s", vendor, skip_result.get("reason", ""))
                skipped += 1
                continue

            # Step 1b: Validate amount — skip invoices with no valid amount
            if not _is_valid_amount(amount):
                logger.info("Skipped invoice from %s: no valid amount (raw=%s)", vendor, amount)
                skipped_no_amount += 1
                continue

            # Step 1c: Dedup by content — skip if already logged
            dedup_key = _build_dedup_key(
                vendor=vendor,
                invoice_number=inv.get("invoice_number", ""),
                invoice_date=inv.get("invoice_date", ""),
                amount=amount_str,
            )
            if _state_manager.is_invoice_logged(dedup_key):
                logger.info("Skipped duplicate invoice: vendor=%s dedup_key=%s", vendor, dedup_key)
                skipped_duplicate += 1
                continue

            # Step 2: Classify
            class_result = classify_department(
                vendor_name=vendor,
                description=description,
                amount=amount_str,
                tool_context=tool_context,
            )
            department = class_result.get("department", "Financiero")

            # Step 3: Upload to Drive (only if we have PDF bytes in state)
            drive_link = ""
            state_key = f"temp:pdf_{message_id}"
            has_pdf = state_key in tool_context.state

            if has_pdf:
                drive_result = upload_to_drive(
                    message_id=message_id,
                    filename=inv.get("filename", "invoice.pdf"),
                    vendor_name=vendor,
                    department=department,
                    invoice_date=inv.get("invoice_date", ""),
                    tool_context=tool_context,
                )
                drive_link = drive_result.get("drive_link", "")

                # Step 4: Upload to GCS
                upload_to_gcs(
                    message_id=message_id,
                    filename=inv.get("filename", "invoice.pdf"),
                    vendor_name=vendor,
                    department=department,
                    invoice_date=inv.get("invoice_date", ""),
                    tool_context=tool_context,
                )

            # Step 5: Log to Sheet
            log_to_sheet(
                invoice_date=inv.get("invoice_date", ""),
                vendor_name=vendor,
                amount=amount_str,
                currency=inv.get("currency", "EUR"),
                department=department,
                source_mailbox=mailbox,
                drive_link=drive_link,
                invoice_number=inv.get("invoice_number", ""),
                message_id=message_id,
                tool_context=tool_context,
            )

            # Step 6: Mark invoice as logged for dedup
            _state_manager.mark_invoice_logged(dedup_key, {
                "vendor": vendor,
                "message_id": message_id,
                "mailbox": mailbox,
                "department": department,
                "amount": amount_str,
            })

            processed += 1
            dept_counts[department] = dept_counts.get(department, 0) + 1
            logger.info(
                "Processed invoice: vendor=%s dept=%s amount=%s",
                vendor, department, amount_str,
            )

        except Exception:
            logger.exception(
                "Failed to process invoice from %s (message_id=%s)",
                vendor, message_id,
            )
            errored += 1
            errors.append({
                "vendor": vendor,
                "message_id": message_id,
                "error": "processing_failed",
            })

    return {
        "status": "success" if not errors else "partial_failure",
        "processed": processed,
        "skipped": skipped,
        "skipped_no_amount": skipped_no_amount,
        "skipped_duplicate": skipped_duplicate,
        "errored": errored,
        "department_breakdown": dept_counts,
        "errors": errors,
    }

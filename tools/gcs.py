"""ADK tool for uploading invoice PDFs to Google Cloud Storage."""

import base64
import logging
import re

import google.cloud.storage as storage
from google.adk.tools import ToolContext

from config import settings

logger = logging.getLogger(__name__)

_UNSAFE_CHARS_PATTERN = re.compile(r"[^\w\-.]")


def _sanitize_segment(value: str) -> str:
    """Replace characters unsafe in GCS object name segments with underscores.

    Slashes are intentionally excluded — the object path structure is built
    by the caller; individual segments must not contain them.

    Args:
        value: Raw string segment to sanitize.

    Returns:
        Sanitized string with only word chars, hyphens, and dots.
    """
    return _UNSAFE_CHARS_PATTERN.sub("_", value)


def _parse_year_month(invoice_date: str) -> str:
    """Extract YYYY-MM from an invoice date string.

    Expects ISO format YYYY-MM-DD. Falls back to 'unknown' on parse failure.

    Args:
        invoice_date: Date string in YYYY-MM-DD format.

    Returns:
        String in YYYY-MM format, or 'unknown' if parsing fails.
    """
    parts = invoice_date.split("-")
    if len(parts) >= 2 and len(parts[0]) == 4 and len(parts[1]) == 2:
        return f"{parts[0]}-{parts[1]}"
    return "unknown"


def upload_to_gcs(
    message_id: str,
    filename: str,
    vendor_name: str,
    department: str,
    invoice_date: str,
    tool_context: ToolContext,
) -> dict:
    """Upload an invoice PDF to the configured Google Cloud Storage bucket.

    Retrieves the PDF bytes stored in agent state under the key
    temp:pdf_{message_id}, then uploads the file to GCS. The object
    path follows the pattern:
        invoices/{department}/{YYYY-MM}/{vendor_name}_{filename}

    Args:
        message_id: Gmail message ID used to locate the PDF in agent state.
        filename: Original attachment filename (e.g. "invoice_123.pdf").
        vendor_name: Name of the vendor who issued the invoice.
        department: Classified department; used as a path prefix in GCS.
        invoice_date: Invoice date in YYYY-MM-DD format; used to build the path.

    Returns:
        On success: {"status": "success", "gcs_uri": str, "public_url": str}
        On error:   {"status": "error", "message": str}
    """
    state_key = f"temp:pdf_{message_id}"
    pdf_b64: str | None = tool_context.state.get(state_key)

    if not pdf_b64:
        logger.error(
            "PDF not found in agent state",
            extra={"message_id": message_id, "state_key": state_key},
        )
        return {"status": "error", "message": f"PDF not found in state for message_id={message_id}"}

    try:
        pdf_bytes = base64.b64decode(pdf_b64)
    except Exception as exc:
        logger.error(
            "Failed to decode PDF from base64",
            extra={"message_id": message_id, "error": str(exc)},
        )
        return {"status": "error", "message": f"Failed to decode PDF bytes: {exc}"}

    year_month = _parse_year_month(invoice_date)
    safe_department = _sanitize_segment(department)
    safe_vendor = _sanitize_segment(vendor_name)
    safe_filename = _sanitize_segment(filename)
    object_path = f"invoices/{safe_department}/{year_month}/{safe_vendor}_{safe_filename}"

    bucket_name = settings.gcs_bucket_name

    try:
        client = storage.Client()
        bucket = client.bucket(bucket_name)
        blob = bucket.blob(object_path)

        blob.upload_from_string(pdf_bytes, content_type="application/pdf")

        gcs_uri = f"gs://{bucket_name}/{object_path}"
        public_url = f"https://storage.googleapis.com/{bucket_name}/{object_path}"

        logger.info(
            "Invoice uploaded to GCS",
            extra={
                "message_id": message_id,
                "gcs_uri": gcs_uri,
                "department": department,
            },
        )

        return {"status": "success", "gcs_uri": gcs_uri, "public_url": public_url}

    except Exception as exc:
        logger.error(
            "GCS upload failed",
            extra={"message_id": message_id, "object_path": object_path, "error": str(exc)},
        )
        return {"status": "error", "message": f"GCS upload failed: {exc}"}

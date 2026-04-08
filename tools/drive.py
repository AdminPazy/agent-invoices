"""ADK tool for uploading invoice PDFs to Google Drive."""

import base64
import io
import logging
import re

from google.adk.tools import ToolContext
from googleapiclient.http import MediaIoBaseUpload

from config import settings
from services.google_auth import get_drive_service

logger = logging.getLogger(__name__)

_UNSAFE_CHARS_PATTERN = re.compile(r"[^\w\-.]")

# Maps lowercase keyword → canonical Drive folder name for known vendors.
# Keywords are tried longest-first so "google workspace" matches before "google".
# Fallback: vendor_name itself is used as the folder name.
VENDOR_FOLDER_MAP: dict[str, str] = {
    # Marketing
    "zirce soluciones": "Zirce Soluciones",
    "google workspace": "Google workspace",
    "google cloud": "Google Cloud",
    "cookie bot": "Cookie bot (Usercentrics)",
    "gus technologies": "Blip (Gus Technologies)",
    "usercentrics": "Cookie bot (Usercentrics)",
    "econsultoria": "Econsultoria",
    "cloudconvert": "Cloudconvert",
    "dinorank": "Dinorank",
    "outbrain": "Outbrain",
    "railway": "Railway",
    "tiktok": "Tiktok ads",
    "webflow": "Webflow",
    "open.ia": "Open.IA",
    "openai": "Open.IA",
    "elevenlabs": "Elevenlabs",
    "netlify": "Netlify",
    "clouper": "Clouper.io",
    "zapier": "Zapier",
    "veed": "Veed",
    "blip": "Blip (Gus Technologies)",
    "meta": "Meta",
    "aws": "AWS",
    # Ventas
    "hubspot": "Hubspot",
    "aircall": "Aircall",
    "pandadoc": "Pandadoc",
    # Otros
    "masmovil": "Masmovil",
    "getnet": "Getnet",
    "sequra": "Sequra",
    "slack": "Slack",
    "cink": "Cink",
}


def _sanitize_name(value: str) -> str:
    """Replace characters that are unsafe in filenames/folder names with underscores."""
    return _UNSAFE_CHARS_PATTERN.sub("_", value)


def _format_date_for_filename(invoice_date: str) -> str:
    """Convert YYYY-MM-DD to YYYY_MM_DD for use in filenames.

    Args:
        invoice_date: Date string in YYYY-MM-DD format.

    Returns:
        Date string with underscores, e.g. '2026_03_10'. Falls back to
        the sanitized original value if the format is unexpected.
    """
    parts = invoice_date.split("-")
    if len(parts) == 3:
        return "_".join(parts)
    return _sanitize_name(invoice_date)


def _get_vendor_folder_name(vendor_name: str) -> str:
    """Return the canonical Drive folder name for a vendor.

    Tries keywords from VENDOR_FOLDER_MAP longest-first as substrings of
    vendor_name (case-insensitive). Falls back to vendor_name itself.
    """
    vendor_lower = vendor_name.lower()
    for keyword in sorted(VENDOR_FOLDER_MAP, key=len, reverse=True):
        if keyword in vendor_lower:
            return VENDOR_FOLDER_MAP[keyword]
    return vendor_name


def _get_or_create_subfolder(service, parent_folder_id: str, folder_name: str) -> str:
    """Return the Drive ID of a subfolder inside parent_folder_id, creating it if needed.

    Args:
        service: Authenticated Drive API v3 resource.
        parent_folder_id: ID of the parent Drive folder.
        folder_name: Name of the subfolder to look up or create.

    Returns:
        Drive file ID of the subfolder.
    """
    safe_name = _sanitize_name(folder_name)
    query = (
        f"name='{safe_name}' and "
        f"'{parent_folder_id}' in parents and "
        f"mimeType='application/vnd.google-apps.folder' and "
        f"trashed=false"
    )
    results = (
        service.files()
        .list(
            q=query,
            fields="files(id)",
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
        )
        .execute()
    )
    existing = results.get("files", [])
    if existing:
        return existing[0]["id"]

    folder_metadata = {
        "name": safe_name,
        "mimeType": "application/vnd.google-apps.folder",
        "parents": [parent_folder_id],
    }
    created = (
        service.files()
        .create(body=folder_metadata, fields="id", supportsAllDrives=True)
        .execute()
    )
    logger.info("Created Drive subfolder", extra={"folder_name": safe_name, "id": created["id"]})
    return created["id"]


def upload_to_drive(
    message_id: str,
    filename: str,
    vendor_name: str,
    department: str,
    invoice_date: str,
    tool_context: ToolContext,
) -> dict:
    """Upload an invoice PDF to a department subfolder inside the configured Drive folder.

    The file is placed in DRIVE_FOLDER_ID/{department}/{vendor_folder}/ and named:
        {YYYY_MM_DD}_{vendor_name}.pdf

    Args:
        message_id: Gmail message ID used to locate the PDF in agent state.
        filename: Original attachment filename (unused in the final name, kept for logging).
        vendor_name: Name of the vendor who issued the invoice.
        department: Classified department; used as the subfolder name.
        invoice_date: Invoice date in YYYY-MM-DD format.

    Returns:
        On success: {"status": "success", "file_id": str, "web_view_link": str}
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

    date_str = _format_date_for_filename(invoice_date)
    safe_vendor = _sanitize_name(vendor_name)
    drive_filename = f"{date_str}_{safe_vendor}.pdf"

    try:
        service = get_drive_service()

        dept_folder_id = _get_or_create_subfolder(service, settings.drive_folder_id, department)
        vendor_folder_name = _get_vendor_folder_name(vendor_name)
        vendor_folder_id = _get_or_create_subfolder(service, dept_folder_id, vendor_folder_name)

        file_metadata = {
            "name": drive_filename,
            "parents": [vendor_folder_id],
        }

        media = MediaIoBaseUpload(
            io.BytesIO(pdf_bytes),
            mimetype="application/pdf",
            resumable=False,
        )

        created_file = (
            service.files()
            .create(
                body=file_metadata,
                media_body=media,
                fields="id,webViewLink",
                supportsAllDrives=True,
            )
            .execute()
        )

        file_id: str = created_file["id"]
        web_view_link: str = created_file.get("webViewLink", "")

        logger.info(
            "Invoice uploaded to Drive",
            extra={
                "message_id": message_id,
                "file_id": file_id,
                "drive_filename": drive_filename,
                "department": department,
                "vendor_folder": vendor_folder_name,
                "vendor_folder_id": vendor_folder_id,
            },
        )

        return {"status": "success", "file_id": file_id, "web_view_link": web_view_link}

    except Exception as exc:
        logger.error(
            "Drive upload failed",
            extra={"message_id": message_id, "drive_filename": drive_filename, "error": str(exc)},
        )
        return {"status": "error", "message": f"Drive upload failed: {exc}"}

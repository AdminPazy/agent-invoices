"""ADK tool for forwarding invoice emails via Gmail API."""

import base64
import logging
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from google.adk.tools import ToolContext

from config import settings
from services.google_auth import get_gmail_service

logger = logging.getLogger(__name__)

_PDF_STATE_KEY_PREFIX = "temp:pdf_"
_GMAIL_USER_ID = "me"


def forward_invoice(
    original_message_id: str,
    mailbox: str,
    vendor_name: str,
    amount: str,
    department: str,
    tool_context: ToolContext,
) -> dict:
    """Forward an invoice email with a summary and the original PDF attachment.

    Retrieves the original Gmail message to extract its subject, constructs a
    forwarded message with a brief summary body, attaches the PDF stored in
    tool context state, and sends it via the Gmail API.

    Args:
        original_message_id: The Gmail message ID of the original invoice email.
        mailbox: The mailbox email address that received the original email.
        vendor_name: The name of the vendor that issued the invoice.
        amount: The invoice amount as a formatted string (e.g. "1,250.00 USD").
        department: The department to which the invoice has been classified.
        tool_context: ADK tool context providing access to shared agent state.

    Returns:
        A dict with keys:
        - "status": "success" or "error"
        - "forwarded_to": destination email address (on success)
        - "subject": the subject line used for the forwarded message (on success)
        - "message": human-readable error description (on error)
    """
    try:
        gmail = get_gmail_service(mailbox)

        original = (
            gmail.users()
            .messages()
            .get(userId=_GMAIL_USER_ID, id=original_message_id, format="metadata")
            .execute()
        )

        original_subject = _extract_subject(original)
        forward_subject = f"[Factura - {department}] {original_subject}"

        pdf_bytes: bytes | None = tool_context.state.get(
            f"{_PDF_STATE_KEY_PREFIX}{original_message_id}"
        )

        mime_message = _build_mime_message(
            to=settings.forward_to_email,
            subject=forward_subject,
            vendor_name=vendor_name,
            amount=amount,
            department=department,
            pdf_bytes=pdf_bytes,
            original_message_id=original_message_id,
        )

        raw_message = base64.urlsafe_b64encode(mime_message.as_bytes()).decode("utf-8")

        gmail.users().messages().send(
            userId=_GMAIL_USER_ID,
            body={"raw": raw_message},
        ).execute()

        logger.info(
            "Invoice email forwarded successfully",
            extra={
                "original_message_id": original_message_id,
                "mailbox": mailbox,
                "forwarded_to": settings.forward_to_email,
                "subject": forward_subject,
            },
        )

        return {
            "status": "success",
            "forwarded_to": settings.forward_to_email,
            "subject": forward_subject,
        }

    except Exception as exc:
        logger.error(
            "Failed to forward invoice email",
            extra={
                "original_message_id": original_message_id,
                "mailbox": mailbox,
                "error": str(exc),
            },
        )
        return {"status": "error", "message": str(exc)}


def _extract_subject(gmail_message: dict) -> str:
    """Extract the Subject header value from a Gmail message metadata response.

    Args:
        gmail_message: The raw Gmail API message resource with metadata format.

    Returns:
        The subject string, or an empty string if the header is absent.
    """
    headers: list[dict] = gmail_message.get("payload", {}).get("headers", [])
    for header in headers:
        if header.get("name", "").lower() == "subject":
            return str(header.get("value", ""))
    return ""


def _build_mime_message(
    to: str,
    subject: str,
    vendor_name: str,
    amount: str,
    department: str,
    pdf_bytes: bytes | None,
    original_message_id: str,
) -> MIMEMultipart:
    """Construct the MIME multipart message for the forwarded invoice.

    Args:
        to: Recipient email address.
        subject: Subject line for the forwarded message.
        vendor_name: Vendor name to include in the body summary.
        amount: Invoice amount to include in the body summary.
        department: Department classification to include in the body summary.
        pdf_bytes: Raw PDF bytes to attach, or None if unavailable.
        original_message_id: Message ID used for fallback attachment filename.

    Returns:
        A fully assembled MIMEMultipart message ready for encoding and sending.
    """
    message = MIMEMultipart()
    message["To"] = to
    message["Subject"] = subject

    body = (
        f"Invoice details:\n\n"
        f"  Vendor:     {vendor_name}\n"
        f"  Amount:     {amount}\n"
        f"  Department: {department}\n\n"
        f"The original PDF invoice is attached."
    )
    message.attach(MIMEText(body, "plain"))

    if pdf_bytes is not None:
        attachment = MIMEApplication(pdf_bytes, _subtype="pdf")
        filename = f"invoice_{original_message_id}.pdf"
        attachment.add_header("Content-Disposition", "attachment", filename=filename)
        message.attach(attachment)
    else:
        logger.warning(
            "No PDF found in state for message; forwarding without attachment",
            extra={"original_message_id": original_message_id},
        )

    return message

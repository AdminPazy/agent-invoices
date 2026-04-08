"""Gmail scanning tool: detects emails with invoice PDF attachments across monitored mailboxes."""

import base64
import email as email_lib
import logging
from datetime import UTC, datetime
from typing import Any

from google.adk.tools import ToolContext

from config import settings
from services.extraction import extract_invoice_data, extract_invoice_data_from_text
from services.google_auth import get_gmail_service
from services.state import StateManager

logger = logging.getLogger(__name__)

# Fallback start date when a mailbox has never been checked before.
_DEFAULT_LOOKBACK_FROM = datetime(2026, 1, 1, tzinfo=UTC)

# Maximum PDF size accepted for processing (20 MB).
_MAX_PDF_SIZE_BYTES = 20 * 1024 * 1024


def scan_mailboxes(tool_context: ToolContext) -> dict[str, Any]:
    """Scan all monitored mailboxes for emails with invoice PDF attachments.

    For each configured mailbox, queries Gmail for messages received since the
    last recorded check (or 2026-01-01 if the mailbox has never been checked).
    PDF attachments are downloaded and analysed with Gemini Vision to determine
    whether they are invoices. Detected invoices are returned as structured
    records ready for further processing (upload, forwarding, logging).

    Already-processed messages are skipped to guarantee idempotency. The
    last-checked timestamp is updated in Firestore after each mailbox is scanned.

    Returns a dict with:
      - status: "success" or "partial_failure"
      - invoices_found: list of invoice records (one per detected invoice PDF)
      - errors: list of error dicts describing any failures encountered
    """
    state_manager = StateManager()
    invoices_found: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    for mailbox in settings.mailbox_list:
        try:
            _scan_single_mailbox(
                mailbox=mailbox,
                state_manager=state_manager,
                tool_context=tool_context,
                invoices_found=invoices_found,
                errors=errors,
            )
        except Exception:
            logger.exception("Unexpected error scanning mailbox '%s'", mailbox)
            errors.append(
                {
                    "mailbox": mailbox,
                    "error": "unexpected_error",
                    "detail": f"Unhandled exception while scanning {mailbox}",
                }
            )

    status = "partial_failure" if errors else "success"
    return {"status": status, "invoices_found": invoices_found, "errors": errors}


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


def _scan_single_mailbox(
    mailbox: str,
    state_manager: StateManager,
    tool_context: ToolContext,
    invoices_found: list[dict[str, Any]],
    errors: list[dict[str, Any]],
) -> None:
    """Scan one mailbox and append results to the shared output lists."""
    logger.info("Scanning mailbox '%s'", mailbox)

    try:
        service = get_gmail_service(mailbox)
    except Exception:
        logger.exception("Failed to build Gmail service for mailbox '%s'", mailbox)
        errors.append(
            {
                "mailbox": mailbox,
                "error": "auth_error",
                "detail": f"Could not authenticate to Gmail for {mailbox}",
            }
        )
        return

    last_checked = state_manager.get_last_checked(mailbox)
    if last_checked is None:
        last_checked = _DEFAULT_LOOKBACK_FROM
        logger.info(
            "No previous last_checked for '%s'; defaulting to %s", mailbox, last_checked
        )

    epoch = int(last_checked.timestamp())
    # Broad query: any PDF attachment OR any attachment in an email that looks like an invoice.
    # This catches PDFs regardless of subject/filename AND non-.pdf attachments
    # from emails with invoice-related keywords.
    _INVOICE_KEYWORDS = (
        "invoice OR billing OR factura OR receipt OR facture OR"
        " \"nota de cargo\" OR \"nota de abono\" OR proforma OR"
        " recharge OR recharged OR \"payment received\" OR \"we charged\" OR"
        " \"auto-recharge\" OR pago OR cobro OR subscripcion OR subscription"
    )
    # No has:attachment requirement — catches payment notification emails (Twilio, ElevenLabs, etc.)
    # that have no PDF but carry charge data in the email body.
    query = f"after:{epoch} (filename:pdf OR subject:({_INVOICE_KEYWORDS}))"

    try:
        messages: list[dict[str, Any]] = []
        page_token: str | None = None
        while True:
            kwargs: dict[str, Any] = {"userId": "me", "q": query, "maxResults": 500}
            if page_token:
                kwargs["pageToken"] = page_token
            response = service.users().messages().list(**kwargs).execute()
            messages.extend(response.get("messages", []))
            page_token = response.get("nextPageToken")
            if not page_token:
                break
    except Exception:
        logger.exception("Gmail list request failed for mailbox '%s'", mailbox)
        errors.append(
            {
                "mailbox": mailbox,
                "error": "gmail_list_error",
                "detail": f"messages.list API call failed for {mailbox}",
            }
        )
        return
    logger.info("Found %d candidate message(s) in '%s'", len(messages), mailbox)

    scan_timestamp = datetime.now(tz=UTC)

    for message_stub in messages:
        message_id: str = message_stub["id"]

        if state_manager.is_message_processed(message_id):
            logger.debug("Skipping already-processed message '%s'", message_id)
            continue

        try:
            _process_message(
                service=service,
                message_id=message_id,
                mailbox=mailbox,
                state_manager=state_manager,
                tool_context=tool_context,
                invoices_found=invoices_found,
                errors=errors,
            )
        except Exception:
            logger.exception(
                "Unexpected error processing message '%s' in mailbox '%s'",
                message_id,
                mailbox,
            )
            errors.append(
                {
                    "mailbox": mailbox,
                    "message_id": message_id,
                    "error": "message_processing_error",
                    "detail": f"Unhandled exception for message {message_id}",
                }
            )

    state_manager.set_last_checked(mailbox, scan_timestamp)
    logger.info("Updated last_checked for '%s' to %s", mailbox, scan_timestamp)


def _process_message(
    service: Any,
    message_id: str,
    mailbox: str,
    state_manager: StateManager,
    tool_context: ToolContext,
    invoices_found: list[dict[str, Any]],
    errors: list[dict[str, Any]],
) -> None:
    """Fetch a full Gmail message, extract PDF attachments, and process invoices."""
    try:
        full_message = (
            service.users()
            .messages()
            .get(userId="me", id=message_id, format="full")
            .execute()
        )
    except Exception:
        logger.exception("Failed to fetch message '%s'", message_id)
        errors.append(
            {
                "mailbox": mailbox,
                "message_id": message_id,
                "error": "gmail_get_error",
                "detail": f"messages.get API call failed for message {message_id}",
            }
        )
        return

    headers = _extract_headers(full_message)
    subject = headers.get("subject", "")
    sender = headers.get("from", "")
    email_date = headers.get("date", "")

    pdf_parts = _collect_pdf_parts(full_message)
    if not pdf_parts:
        # No PDF — try extracting invoice data from the email body (e.g. Twilio, ElevenLabs)
        body_text = _extract_email_body(full_message)
        if body_text:
            extraction_result = extract_invoice_data_from_text(body_text, subject, sender)
            if extraction_result.get("is_invoice"):
                invoice_record: dict[str, Any] = {
                    "message_id": message_id,
                    "mailbox": mailbox,
                    "subject": subject,
                    "sender": sender,
                    "date": email_date,
                    "filename": "",
                    "vendor_name": extraction_result.get("vendor_name", ""),
                    "invoice_number": extraction_result.get("invoice_number"),
                    "amount": extraction_result.get("amount"),
                    "currency": extraction_result.get("currency", ""),
                    "invoice_date": extraction_result.get("invoice_date"),
                    "description": extraction_result.get("description", ""),
                    "department": "",
                    "confidence": extraction_result.get("confidence", 0.0),
                }
                invoices_found.append(invoice_record)
                logger.info(
                    "Invoice detected from email body: message_id=%s vendor=%s",
                    message_id,
                    invoice_record["vendor_name"],
                )
                state_manager.mark_message_processed(
                    message_id,
                    {"mailbox": mailbox, "subject": subject, "result": "invoice_found"},
                )
                return
        logger.debug("Message '%s' has no PDF parts and no invoice in body — skipping", message_id)
        state_manager.mark_message_processed(
            message_id,
            {"mailbox": mailbox, "subject": subject, "result": "no_pdf_attachments"},
        )
        return

    invoice_found_in_message = False

    for part in pdf_parts:
        filename: str = part.get("filename") or "attachment.pdf"
        body = part.get("body", {})
        attachment_id: str | None = body.get("attachmentId")
        inline_data: str | None = body.get("data")

        # Determine attachment size before downloading.
        attachment_size = body.get("size", 0)
        if attachment_size > _MAX_PDF_SIZE_BYTES:
            logger.warning(
                "Skipping attachment '%s' in message '%s': size %d bytes exceeds limit",
                filename,
                message_id,
                attachment_size,
            )
            continue

        if attachment_id:
            pdf_bytes = _download_attachment(service, message_id, attachment_id)
        elif inline_data:
            pdf_bytes = base64.urlsafe_b64decode(inline_data + "==")
        else:
            logger.warning(
                "PDF part '%s' in message '%s' has neither attachmentId nor inline data",
                filename,
                message_id,
            )
            continue

        # Handle double-encoded stubs: Gmail sometimes returns base64(base64(PDF))
        pdf_bytes = _ensure_pdf_bytes(pdf_bytes)

        if len(pdf_bytes) > _MAX_PDF_SIZE_BYTES:
            logger.warning(
                "Skipping PDF '%s' in message '%s': downloaded size %d bytes exceeds limit",
                filename,
                message_id,
                len(pdf_bytes),
            )
            continue

        # If bytes are not a valid PDF, try raw MIME fallback (handles forwarded/stub attachments)
        if not pdf_bytes or not pdf_bytes.startswith(b"%PDF"):
            logger.warning(
                "Attachment '%s' in message '%s' is not valid PDF (%d bytes, header=%r) — trying raw fallback",
                filename,
                message_id,
                len(pdf_bytes),
                pdf_bytes[:8] if pdf_bytes else b"",
            )
            pdf_bytes = _extract_pdf_from_raw_message(service, message_id, filename) or b""
            if not pdf_bytes or not pdf_bytes.startswith(b"%PDF"):
                logger.warning(
                    "Skipping '%s' in message '%s': raw fallback also failed",
                    filename,
                    message_id,
                )
                continue

        extraction_result = extract_invoice_data(pdf_bytes, filename)
        if not extraction_result.get("is_invoice"):
            logger.info(
                "Attachment '%s' in message '%s' is not an invoice: %s",
                filename,
                message_id,
                extraction_result.get("error", "unknown"),
            )
            continue

        # Store PDF bytes in agent state for downstream tools.
        state_key = f"temp:pdf_{message_id}"
        tool_context.state[state_key] = base64.b64encode(pdf_bytes).decode("utf-8")

        invoice_record: dict[str, Any] = {
            "message_id": message_id,
            "mailbox": mailbox,
            "subject": subject,
            "sender": sender,
            "date": email_date,
            "filename": filename,
            "vendor_name": extraction_result.get("vendor_name", ""),
            "invoice_number": extraction_result.get("invoice_number"),
            "amount": extraction_result.get("amount"),
            "currency": extraction_result.get("currency", ""),
            "invoice_date": extraction_result.get("invoice_date"),
            "description": extraction_result.get("description", ""),
            "department": "",
            "confidence": extraction_result.get("confidence", 0.0),
        }
        invoices_found.append(invoice_record)
        invoice_found_in_message = True

        logger.info(
            "Invoice detected: message_id=%s filename=%s vendor=%s",
            message_id,
            filename,
            invoice_record["vendor_name"],
        )

    state_manager.mark_message_processed(
        message_id,
        {
            "mailbox": mailbox,
            "subject": subject,
            "result": "invoice_found" if invoice_found_in_message else "no_invoice",
        },
    )


def _extract_headers(message: dict[str, Any]) -> dict[str, str]:
    """Return a lower-cased header name → value mapping from a Gmail message."""
    payload = message.get("payload", {})
    headers: list[dict[str, str]] = payload.get("headers", [])
    return {h["name"].lower(): h["value"] for h in headers if "name" in h and "value" in h}


def _collect_pdf_parts(message: dict[str, Any]) -> list[dict[str, Any]]:
    """Walk the MIME tree and return all parts with a PDF MIME type or .pdf filename."""
    pdf_parts: list[dict[str, Any]] = []
    payload = message.get("payload", {})
    _walk_parts(payload, pdf_parts)
    return pdf_parts


def _walk_parts(part: dict[str, Any], accumulator: list[dict[str, Any]]) -> None:
    """Recursively walk MIME parts, collecting PDF attachments."""
    mime_type: str = part.get("mimeType", "")
    filename: str = part.get("filename", "")

    is_pdf = (
        mime_type == "application/pdf"
        or filename.lower().endswith(".pdf")
        or (mime_type == "application/octet-stream" and filename != "")
    )
    if is_pdf and (part.get("body", {}).get("attachmentId") or part.get("body", {}).get("data")):
        accumulator.append(part)

    for sub_part in part.get("parts", []):
        _walk_parts(sub_part, accumulator)


def _extract_email_body(message: dict[str, Any]) -> str:
    """Extract the best available text content from a Gmail message payload.

    Prefers plain text over HTML. Falls back to stripping basic HTML tags.
    Returns an empty string if no body content is found.
    """
    payload = message.get("payload", {})
    plain = _find_body_part(payload, "text/plain")
    if plain:
        return plain
    html = _find_body_part(payload, "text/html")
    if html:
        # Very basic HTML tag stripping — good enough for Gemini
        import re
        return re.sub(r"<[^>]+>", " ", html)
    return ""


def _find_body_part(part: dict[str, Any], mime_type: str) -> str:
    """Recursively search the MIME tree for a part with the given mime type and return its text."""
    if part.get("mimeType") == mime_type:
        data = part.get("body", {}).get("data", "")
        if data:
            return base64.urlsafe_b64decode(data + "==").decode("utf-8", errors="replace")
    for sub in part.get("parts", []):
        result = _find_body_part(sub, mime_type)
        if result:
            return result
    return ""


def _ensure_pdf_bytes(data: bytes) -> bytes:
    """Decode a second base64 layer if Gmail returned double-encoded stub attachment bytes.

    Forwarded-message stubs sometimes have their attachment stored as base64 text
    (the base64 of the original PDF) rather than the raw PDF bytes. After the first
    decode the result starts with b'JVBERi0x' (the base64 encoding of '%PDF-1.').
    This function detects that case and applies one additional decode.
    """
    if not data or data.startswith(b"%PDF"):
        return data
    try:
        decoded = base64.urlsafe_b64decode(data + b"==")
        if decoded.startswith(b"%PDF"):
            logger.debug("Applied second base64 decode to resolve double-encoded PDF stub")
            return decoded
    except Exception:
        pass
    return data


def _download_attachment(service: Any, message_id: str, attachment_id: str) -> bytes:
    """Download a Gmail attachment and return its raw bytes.

    Args:
        service: An authenticated Gmail API Resource.
        message_id: The Gmail message ID that owns the attachment.
        attachment_id: The attachment ID returned by the messages.get() call.

    Returns:
        Raw bytes of the attachment.

    Raises:
        googleapiclient.errors.HttpError: If the Gmail API call fails.
    """
    response = (
        service.users()
        .messages()
        .attachments()
        .get(userId="me", messageId=message_id, id=attachment_id)
        .execute()
    )
    data: str = response.get("data", "")
    return base64.urlsafe_b64decode(data + "==")


def _extract_pdf_from_raw_message(
    service: Any, message_id: str, target_filename: str
) -> bytes | None:
    """Fetch the raw RFC 2822 message and extract a PDF attachment by filename.

    Used as fallback when attachments.get() returns invalid/stub bytes.
    The raw format contains the full MIME body with actual attachment bytes
    embedded as base64, bypassing Gmail's attachment token mechanism.

    Args:
        service: An authenticated Gmail API Resource.
        message_id: The Gmail message ID.
        target_filename: The PDF filename to look for inside the MIME tree.

    Returns:
        Raw PDF bytes if found and valid, otherwise None.
    """
    try:
        response = (
            service.users()
            .messages()
            .get(userId="me", id=message_id, format="raw")
            .execute()
        )
        raw_data: str = response.get("raw", "")
        raw_bytes = base64.urlsafe_b64decode(raw_data + "==")
        msg = email_lib.message_from_bytes(raw_bytes)

        for part in msg.walk():
            content_type = part.get_content_type()
            fname = part.get_filename() or ""
            is_pdf = content_type == "application/pdf" or (
                fname.lower().endswith(".pdf")
                and content_type in ("application/octet-stream", "")
            )
            if not is_pdf:
                continue
            # Match by filename — fall back to first PDF found if no name match
            if fname == target_filename or not target_filename:
                payload = part.get_payload(decode=True)
                if isinstance(payload, bytes):
                    payload = _ensure_pdf_bytes(payload)
                    if payload.startswith(b"%PDF"):
                        logger.info(
                            "Raw fallback succeeded for '%s' in message '%s' (%d bytes)",
                            fname,
                            message_id,
                            len(payload),
                        )
                        return payload

        # Second pass: return any valid PDF if filename didn't match
        for part in msg.walk():
            content_type = part.get_content_type()
            fname = part.get_filename() or ""
            is_pdf = content_type == "application/pdf" or fname.lower().endswith(".pdf")
            if is_pdf:
                payload = part.get_payload(decode=True)
                if isinstance(payload, bytes):
                    payload = _ensure_pdf_bytes(payload)
                    if payload.startswith(b"%PDF"):
                        logger.info(
                            "Raw fallback (any PDF) succeeded for message '%s' (%d bytes)",
                            message_id,
                            len(payload),
                        )
                        return payload

    except Exception:
        logger.exception("Raw message fallback failed for message '%s'", message_id)

    return None

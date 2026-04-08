"""Invoice data extraction service using Gemini Vision multimodal input."""

import json
import logging
from typing import Any

from google import genai
from google.genai import types

logger = logging.getLogger(__name__)

MAX_PDF_SIZE_BYTES = 20 * 1024 * 1024  # 20 MB

EXTRACTION_PROMPT = """Analyze the attached PDF and determine if it is an invoice or bill.

If it IS an invoice, extract the following fields and respond with a JSON object:
{
  "is_invoice": true,
  "vendor_name": "<string: name of the vendor or supplier>",
  "invoice_number": "<string: invoice or bill number, null if not found>",
  "amount": <float: total amount due, null if not found>,
  "currency": "<string: ISO 4217 currency code, e.g. USD, EUR, MXN>",
  "invoice_date": "<string: invoice date in ISO 8601 format YYYY-MM-DD, null if not found>",
  "description": "<string: brief description of goods or services, max 200 chars>",
  "confidence": <float between 0.0 and 1.0: your confidence that the extracted data is correct>
}

If the document is NOT an invoice (e.g. contract, report, receipt for non-business purposes,
or any other document type), respond with:
{
  "is_invoice": false,
  "error": "not_an_invoice"
}

Rules:
- Respond ONLY with a valid JSON object, no markdown, no explanation.
- For amount, use a plain float (e.g. 1234.56), not a string.
- For confidence, use 1.0 if all main fields were found clearly, lower if data was ambiguous
  or partially missing.
- If the document looks like an invoice but data is hard to read, set is_invoice to true
  and lower the confidence.
"""


TEXT_EXTRACTION_PROMPT = """Analyze the following email content and determine if it represents a payment, charge, invoice, or bill.

If it IS an invoice/payment/charge, extract the following fields and respond with a JSON object:
{
  "is_invoice": true,
  "vendor_name": "<string: name of the vendor or service provider>",
  "invoice_number": "<string: invoice, receipt or transaction number, null if not found>",
  "amount": <float: total amount charged or due, null if not found>,
  "currency": "<string: ISO 4217 currency code, e.g. USD, EUR, MXN>",
  "invoice_date": "<string: charge or invoice date in ISO 8601 format YYYY-MM-DD, null if not found>",
  "description": "<string: brief description of the service or product charged, max 200 chars>",
  "confidence": <float between 0.0 and 1.0>
}

If the email is NOT a payment or invoice notification, respond with:
{
  "is_invoice": false,
  "error": "not_an_invoice"
}

Rules:
- Auto-recharge notifications, payment receipts, and balance top-ups count as invoices.
- Respond ONLY with a valid JSON object, no markdown, no explanation.
- For amount, use a plain float (e.g. 1234.56), not a string.

Email content:
"""


def extract_invoice_data_from_text(body_text: str, subject: str, sender: str) -> dict[str, Any]:
    """Extract structured invoice data from an email body (no PDF attachment).

    Used for services like Twilio or ElevenLabs that send payment notifications
    as plain HTML emails without a PDF attachment.

    Args:
        body_text: Plain text or HTML content of the email body.
        subject: Email subject line.
        sender: Sender address, used for vendor name inference.

    Returns:
        Same shape as extract_invoice_data().
    """
    context = f"Subject: {subject}\nFrom: {sender}\n\n{body_text[:8000]}"
    try:
        client = genai.Client()
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=TEXT_EXTRACTION_PROMPT + context,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.1,
            ),
        )
    except Exception:
        logger.exception("Gemini API call failed for email body extraction (subject=%r)", subject)
        return {"is_invoice": False, "error": "api_error"}

    raw_text = response.text if response.text else ""
    try:
        result: dict[str, Any] = json.loads(raw_text)
    except json.JSONDecodeError:
        logger.error("Failed to parse Gemini JSON for body extraction. Raw: %s", raw_text[:500])
        return {"is_invoice": False, "error": "malformed_response"}

    if not isinstance(result, dict):
        return {"is_invoice": False, "error": "malformed_response"}

    if not result.get("is_invoice"):
        return {"is_invoice": False, "error": result.get("error", "not_an_invoice")}

    confidence = result.get("confidence", 0.0)
    if isinstance(confidence, (int, float)) and confidence < 0.5:
        result["needs_review"] = True

    return result


def extract_invoice_data(pdf_bytes: bytes, filename: str) -> dict[str, Any]:
    """Extract structured invoice data from a PDF using Gemini Vision.

    Args:
        pdf_bytes: Raw bytes of the PDF file.
        filename: Original filename, used only for logging context.

    Returns:
        A dict with extracted invoice fields on success, or an error dict on failure.
        Successful response shape:
            {
                "is_invoice": True,
                "vendor_name": str,
                "invoice_number": str | None,
                "amount": float | None,
                "currency": str,
                "invoice_date": str | None,   # YYYY-MM-DD
                "description": str,
                "confidence": float,
                "needs_review": bool,          # present only when confidence < 0.5
            }
        Error response shape:
            {"is_invoice": False, "error": str}
    """
    if len(pdf_bytes) > MAX_PDF_SIZE_BYTES:
        logger.warning(
            "Skipping PDF '%s': size %d bytes exceeds 20 MB limit",
            filename,
            len(pdf_bytes),
        )
        return {"is_invoice": False, "error": "pdf_too_large"}

    try:
        client = genai.Client()
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=[
                types.Content(
                    role="user",
                    parts=[
                        types.Part.from_bytes(data=pdf_bytes, mime_type="application/pdf"),
                        types.Part.from_text(text=EXTRACTION_PROMPT),
                    ],
                )
            ],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.1,
            ),
        )
    except Exception:
        logger.exception("Gemini API call failed for file '%s'", filename)
        return {"is_invoice": False, "error": "api_error"}

    raw_text = response.text if response.text else ""

    try:
        result: dict[str, Any] = json.loads(raw_text)
    except json.JSONDecodeError:
        logger.error(
            "Failed to parse Gemini JSON response for file '%s'. Raw response: %s",
            filename,
            raw_text[:500],
        )
        return {"is_invoice": False, "error": "malformed_response"}

    if not isinstance(result, dict):
        logger.error("Unexpected response shape for file '%s': %r", filename, result)
        return {"is_invoice": False, "error": "malformed_response"}

    if not result.get("is_invoice"):
        return {"is_invoice": False, "error": result.get("error", "not_an_invoice")}

    confidence = result.get("confidence", 0.0)
    if isinstance(confidence, (int, float)) and confidence < 0.5:
        result["needs_review"] = True

    return result

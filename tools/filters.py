"""Invoice filtering tool: detects invoices that should be skipped."""

import logging

from google.adk.tools import ToolContext

logger = logging.getLogger(__name__)

# Keywords that identify funeral-related invoices (case-insensitive)
_FUNERAL_KEYWORDS: tuple[str, ...] = (
    "funeral",
    "funeraria",
    "funerario",
    "funeraris",
    "funerals",
    "sepelio",
    "entierro",
    "cremación",
    "cremacion",
    "defunción",
    "defuncion",
    "tanatorio",
    "servicio fúnebre",
    "servicio funebre",
    "pompas fúnebres",
    "pompas funebres",
    "serveis funeraris",
    "serveis fúnebres",
)


def should_skip_invoice(
    vendor_name: str,
    description: str,
    source_mailbox: str,
    tool_context: ToolContext,
) -> dict:
    """Determine whether an invoice should be skipped and not processed.

    Checks the vendor name and description against a list of blocked keywords.
    Currently blocks funeral-related invoices (regardless of source mailbox).

    Args:
        vendor_name: Name of the vendor or supplier on the invoice.
        description: Description of goods or services from the invoice.
        source_mailbox: The mailbox address that received the email.

    Returns:
        A dict with keys:
        - "skip": True if the invoice should be skipped, False otherwise.
        - "reason": Human-readable explanation (only present when skip is True).
    """
    vendor_lower = vendor_name.lower()
    description_lower = description.lower()

    for keyword in _FUNERAL_KEYWORDS:
        if keyword in vendor_lower or keyword in description_lower:
            logger.info(
                "Invoice flagged for skip — funeral keyword matched",
                extra={
                    "vendor": vendor_name,
                    "matched_keyword": keyword,
                    "source_mailbox": source_mailbox,
                },
            )
            return {
                "skip": True,
                "reason": f"Funeral-related invoice detected (keyword: '{keyword}'). "
                f"Not storing, forwarding, or logging per policy.",
            }

    return {"skip": False}

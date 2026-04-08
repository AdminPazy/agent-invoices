"""Department classifier tool: rule-based matching with LLM fallback."""

import json
import logging

from google import genai
from google.adk.tools import ToolContext
from google.genai import types

from config import settings

logger = logging.getLogger(__name__)

VALID_DEPARTMENTS = ("Marketing", "Operaciones", "Tecnología", "Financiero", "B2B", "Ventas")
DEFAULT_DEPARTMENT = "Financiero"
CLASSIFICATION_PROMPT_TEMPLATE = """\
You are an accounts-payable assistant. Classify the following invoice into exactly one department.

Vendor: {vendor_name}
Description: {description}
Amount: {amount}

Valid departments: Marketing, Operaciones, Tecnología, Financiero, B2B, Ventas

Rules:
- Marketing: advertising, media, design agencies, social media platforms, branding, SEO
- Operaciones: logistics, facilities, supplies, maintenance, HR services
- Tecnología: software, cloud infrastructure, hardware, IT services, SaaS tools
- Financiero: banking, insurance, legal, accounting, tax services, payment processing
- B2B: business-to-business services, partnerships, inter-company transactions
- Ventas: CRM, sales tools, outbound sales platforms, lead generation, sales enablement

Respond with a JSON object containing:
- "department": one of the valid departments above (string)
- "confidence": your confidence score between 0.0 and 1.0 (float)

Example: {{"department": "Tecnología", "confidence": 0.92}}
"""


def classify_department(
    vendor_name: str,
    description: str,
    amount: str,
    tool_context: ToolContext,
) -> dict:
    """Classify an invoice into a department using rule-based matching or LLM fallback.

    Attempts to match the vendor name or description against configured classification
    rules. If no rule matches, uses Gemini to classify the invoice into one of the
    valid departments: Marketing, Operaciones, Tecnología, Financiero, B2B.

    Args:
        vendor_name: Name of the invoice vendor or supplier.
        description: Brief description of the goods or services invoiced.
        amount: Invoice total amount as a string (e.g. "1500.00").

    Returns:
        A dict with keys:
            - department (str): Classified department name.
            - method (str): "rule" if matched by rule, "llm" if classified by model.
            - confidence (float): 1.0 for rule matches; model-reported confidence for LLM.
    """
    rule_result = _match_rules(vendor_name, description)
    if rule_result is not None:
        logger.info(
            "Classified by rule",
            extra={"vendor": vendor_name, "department": rule_result},
        )
        return {"department": rule_result, "method": "rule", "confidence": 1.0}

    logger.info(
        "No rule match — falling back to LLM",
        extra={"vendor": vendor_name},
    )
    return _classify_with_llm(vendor_name, description, amount)


def _match_rules(vendor_name: str, description: str) -> str | None:
    """Return the department if any rule keyword matches vendor or description."""
    vendor_lower = vendor_name.lower()
    description_lower = description.lower()

    for keyword, department in settings.rules_dict.items():
        keyword_lower = keyword.lower()
        if keyword_lower in vendor_lower or keyword_lower in description_lower:
            return department

    return None


def _classify_with_llm(vendor_name: str, description: str, amount: str) -> dict:
    """Call Gemini to classify the invoice and return a result dict."""
    prompt = CLASSIFICATION_PROMPT_TEMPLATE.format(
        vendor_name=vendor_name,
        description=description,
        amount=amount,
    )

    try:
        client = genai.Client()
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.1,
            ),
        )

        raw_text = (response.text or "").strip()
        parsed = json.loads(raw_text)

        department = parsed.get("department", DEFAULT_DEPARTMENT)
        if department not in VALID_DEPARTMENTS:
            logger.warning(
                "LLM returned unknown department, using default",
                extra={"returned": department, "default": DEFAULT_DEPARTMENT},
            )
            department = DEFAULT_DEPARTMENT

        confidence = float(parsed.get("confidence", 0.5))
        confidence = max(0.0, min(1.0, confidence))

        logger.info(
            "Classified by LLM",
            extra={"vendor": vendor_name, "department": department, "confidence": confidence},
        )
        return {"department": department, "method": "llm", "confidence": confidence}

    except Exception as exc:
        logger.error(
            "LLM classification failed, using default department",
            extra={"vendor": vendor_name, "error": str(exc)},
        )
        return {
            "department": DEFAULT_DEPARTMENT,
            "method": "llm",
            "confidence": 0.0,
        }

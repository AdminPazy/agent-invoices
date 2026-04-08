"""Non-interactive entrypoint for running the invoice pipeline as a Cloud Run Job.

Bypasses the LLM agent and calls tools directly for batch processing.
The pipeline is fully deterministic: scan → filter → classify → upload → log.
"""

import asyncio
import json
import logging
import sys

from dotenv import load_dotenv

# Load .env from Cloud Run secret mount first, then fall back to local .env
load_dotenv("/config/.env", override=False)
load_dotenv(".env", override=False)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(name)s - %(message)s",
)

logger = logging.getLogger(__name__)


class _ToolState:
    """Minimal stand-in for ToolContext used by ADK tools.

    The tools only access `tool_context.state` as a dict to store/retrieve
    temporary PDF bytes keyed by message_id. This lightweight wrapper avoids
    pulling in the full ADK runtime for batch execution.
    """

    def __init__(self) -> None:
        self.state: dict = {}


def main() -> None:
    from tools.gmail import scan_mailboxes
    from tools.pipeline import process_invoices

    ctx = _ToolState()

    logger.info("Starting invoice processing run (direct pipeline)")

    # Step 1: Scan all mailboxes
    scan_result = scan_mailboxes(tool_context=ctx)

    invoices = scan_result.get("invoices_found", [])
    errors = scan_result.get("errors", [])

    if errors:
        logger.warning("Scan errors: %s", json.dumps(errors, indent=2))

    logger.info(
        "Scan complete: %d invoices found, %d errors",
        len(invoices),
        len(errors),
    )

    if not invoices:
        logger.info("No invoices to process — done")
        return

    # Step 2: Process all invoices through the pipeline
    summary = process_invoices(
        invoices_json=json.dumps(invoices),
        tool_context=ctx,
    )

    logger.info("Pipeline complete: %s", json.dumps(summary, indent=2))
    logger.info("Invoice processing run completed")


if __name__ == "__main__":
    main()
    sys.exit(0)

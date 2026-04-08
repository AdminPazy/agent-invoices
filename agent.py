"""ADK root agent for invoice processing.

Entry point required by ADK CLI. Defines root_agent with all tools
for scanning mailboxes and processing invoices in batch.
"""

from google.adk.agents import Agent

from tools.gmail import scan_mailboxes
from tools.pipeline import process_invoices

AGENT_INSTRUCTION = """\
You are an autonomous invoice processing agent for an organization. Your job is to scan
monitored Gmail mailboxes for emails with invoice attachments, extract their data,
classify them by department, store them, and log everything.

## Workflow

Execute these steps in order:

### Step 1: Scan mailboxes
Call `scan_mailboxes` to check all monitored mailboxes for new emails with invoices.
This returns a list of detected invoices with extracted data (vendor, amount, date, etc.)

**IMPORTANT:** Check the `errors` field. If `status` is `"partial_failure"`, report which
mailboxes failed and why.

If no invoices are found and there are no errors, report that and stop.

### Step 2: Process all invoices
Call `process_invoices` passing the `invoices_found` list as a JSON string.
This tool handles the entire pipeline for each invoice:
  - Filters out funeral-related invoices
  - Classifies department (rule-based + LLM fallback)
  - Uploads PDF to Drive and GCS
  - Logs to Google Sheet

### Step 3: Summary
Report the results from process_invoices: total processed,
skipped (filtered + no_amount + duplicates), errors, department breakdown.

## Important rules
- Always pass the COMPLETE invoices_found list as JSON to process_invoices.
- Do not try to process invoices one by one — use process_invoices for the whole batch.
- Do not invent or hallucinate data. Only use data returned by the tools.
"""

root_agent = Agent(
    name="invoice_processor",
    model="gemini-2.5-flash",
    description="Autonomous agent that scans Gmail mailboxes for invoices, extracts data, "
    "classifies by department, uploads to Drive/GCS, and logs to Google Sheets.",
    instruction=AGENT_INSTRUCTION,
    tools=[
        scan_mailboxes,
        process_invoices,
    ],
)

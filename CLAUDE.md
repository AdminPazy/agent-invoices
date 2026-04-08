# Agent Invoices

Agente ADK que monitorea múltiples buzones de correo de la organización, detecta emails con facturas adjuntas (PDF), las procesa automáticamente: extrae datos, las almacena en Drive + GCS, las reenvía a un mail configurable, y registra cada factura en un Google Sheet clasificada por departamento.

## Business Context

- **Problema:** Las facturas llegan a distintos buzones de la organización y se procesan manualmente — se pierden, se retrasan, no se clasifican.
- **Solución:** Un agente autónomo que cada hora revisa los buzones, detecta facturas, las extrae, clasifica y registra automáticamente.
- **Usuarios:** Equipo de finanzas/administración (consumidores del Sheet y Drive). No hay UI — el agente corre como servicio.
- **Buzones monitoreados:** 2-5 cuentas fijas configuradas por variable de entorno.
- **Departamentos de clasificación:** Marketing, Operaciones, Tecnología, Financiero.

## Stack

| Capa | Tecnología | Versión |
|------|-----------|---------|
| Agent Framework | Google ADK | >=1.27.0 |
| Model | Gemini 2.5 Flash | latest |
| Runtime | Python | 3.12 |
| Google APIs | Gmail, Drive, Sheets, Cloud Storage | v1 |
| Auth | Service Account + Domain-Wide Delegation | - |
| Scheduling | Cloud Scheduler → Cloud Run | - |
| State persistence | Firestore | - |
| PDF extraction | Gemini Vision (multimodal) | - |
| Tests | pytest + pytest-asyncio | latest |
| Linting | Ruff + mypy | latest |

## Project Structure

```
agent_invoices/
├── CLAUDE.md
├── pyproject.toml
├── requirements.txt
├── .env.example
├── .gitignore
├── agent.py                    # ADK root_agent (entry point obligatorio)
├── config.py                   # Settings via env vars (Pydantic Settings)
├── tools/
│   ├── __init__.py
│   ├── gmail.py                # Tool: scan emails, detect invoices, download attachments
│   ├── drive.py                # Tool: upload invoice PDF to Google Drive
│   ├── gcs.py                  # Tool: upload invoice PDF to Cloud Storage bucket
│   ├── sheets.py               # Tool: append row to Google Sheet
│   ├── forward.py              # Tool: forward invoice email to configured address
│   └── classifier.py           # Rule-based + LLM fallback department classification
├── services/
│   ├── __init__.py
│   ├── google_auth.py          # Service account + delegation setup
│   ├── state.py                # Firestore: last_checked timestamp per mailbox
│   └── extraction.py           # Gemini Vision: extract invoice data from PDF
├── tests/
│   ├── __init__.py
│   ├── conftest.py
│   ├── test_tools/
│   │   ├── test_gmail.py
│   │   ├── test_drive.py
│   │   ├── test_gcs.py
│   │   ├── test_sheets.py
│   │   ├── test_forward.py
│   │   └── test_classifier.py
│   └── test_services/
│       ├── test_extraction.py
│       └── test_state.py
├── Dockerfile
└── cloudbuild.yaml
```

## Commands

```bash
# Setup
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Dev — run agent locally with ADK UI
adk web .

# Dev — run agent CLI
adk run .

# Test
pytest tests/ -v

# Test with coverage
pytest tests/ --cov=. --cov-report=term-missing

# Lint
ruff check . && ruff format --check .

# Type check
mypy . --ignore-missing-imports

# Deploy to Cloud Run
adk deploy cloud_run \
  --project=$GOOGLE_CLOUD_PROJECT \
  --region=$GOOGLE_CLOUD_REGION \
  .
```

## Environment Variables

```bash
# Google Cloud
GOOGLE_CLOUD_PROJECT=             # GCP project ID
GOOGLE_CLOUD_REGION=us-central1   # Deploy region
GOOGLE_APPLICATION_CREDENTIALS=   # Path to service account key JSON (local dev only)

# Mailboxes to monitor (comma-separated)
MONITORED_MAILBOXES=billing@company.com,admin@company.com,info@company.com

# Google Drive
DRIVE_FOLDER_ID=                  # ID of the shared Drive folder for invoices

# Cloud Storage
GCS_BUCKET_NAME=                  # Bucket name for invoice PDFs

# Google Sheets
SHEETS_SPREADSHEET_ID=            # ID of the Google Sheet for the invoice log

# Forwarding
FORWARD_TO_EMAIL=                 # Email address to forward invoices to

# Classification rules (JSON, optional — LLM fallback if no match)
# Format: {"vendor_keyword": "department", ...}
CLASSIFICATION_RULES={"google ads": "marketing", "meta ads": "marketing", "aws": "tecnología"}

# Firestore
FIRESTORE_COLLECTION=agent_invoices_state  # Collection for last_checked timestamps
```

## Architecture Decisions

### 1. Service Account + Domain-Wide Delegation
**Decisión:** Usar una Service Account con delegación a nivel de dominio en lugar de OAuth por usuario.
**Razón:** El agente necesita acceder a 2-5 buzones sin interacción humana. Con delegation, la SA impersona cada buzón sin tokens de refresh que expiren.
**Requisito:** Un admin de Google Workspace debe autorizar los scopes de la SA en Admin Console → Security → API Controls.

### 2. Gemini Vision para extracción de datos de facturas
**Decisión:** Pasar el PDF como input multimodal a Gemini en lugar de usar pdfplumber/PyMuPDF.
**Razón:** Las facturas tienen formatos muy variados. El LLM maneja layouts desconocidos sin código de parsing por proveedor. Más robusto y menos código.
**Trade-off:** Más caro por invocación que parsing local, pero el volumen esperado (decenas/hora) lo hace negligible.

### 3. Clasificación: reglas + LLM fallback
**Decisión:** Primero intentar match por reglas (vendor keyword → departamento). Si no hay match, pedirle al LLM que clasifique basado en el contenido de la factura.
**Razón:** Las reglas son predecibles y auditables para proveedores conocidos. El LLM cubre proveedores nuevos sin necesidad de actualizar config.

### 4. Cloud Scheduler + Cloud Run (no Pub/Sub push)
**Decisión:** Trigger por cron cada hora en lugar de push notifications de Gmail.
**Razón:** Gmail push notifications requieren un dominio verificado, configuración de watch(), y manejo de renovación cada 7 días. Un cron cada hora es más simple, predecible, y suficiente para el caso de uso. El agente guarda en Firestore el timestamp del último email procesado por buzón para no reprocesar.

### 5. Dual storage: Drive + GCS
**Decisión:** Subir cada factura tanto a Drive como a GCS.
**Razón:** Drive es accesible para el equipo no-técnico (finanzas). GCS es el backup programático, más barato para retención a largo plazo, y permite pipelines futuros.

## Agent Design

### Root Agent
Un solo `LlmAgent` con 5 tools. No necesita multi-agente — el flujo es secuencial y determinista:

1. `scan_mailboxes()` → lista de emails con facturas adjuntas desde last_checked
2. Para cada factura detectada:
   - `extract_invoice_data()` → extrae vendor, amount, date del PDF
   - `upload_to_drive()` → sube PDF a carpeta de Drive
   - `upload_to_gcs()` → sube PDF a bucket
   - `forward_invoice()` → reenvía el email original
   - `log_to_sheet()` → añade fila al Sheet con los datos extraídos + clasificación

### Tool Naming Convention
Cada tool es una función Python con type hints y docstring completo. ADK infiere el schema automáticamente.

### State Management
- `app:last_checked_{mailbox}` → timestamp del último email procesado por buzón (Firestore-backed)
- No se usa `temp:` ni `user:` — todo es estado de aplicación

## Rules

- **Archivo entry point:** siempre `agent.py` con variable `root_agent` — requerido por ADK CLI
- **Tools como funciones puras:** cada tool recibe inputs explícitos, no lee globals
- **No swallow exceptions:** si una tool falla (ej: no puede subir a Drive), el agente debe loggear el error y continuar con la siguiente factura, no abortar el batch
- **Idempotencia:** antes de procesar un email, verificar que no se haya procesado ya (por message_id en Firestore). Evita duplicados si el agente se ejecuta dos veces en el mismo periodo
- **Secrets:** nunca en código. Service account key solo en local dev; en Cloud Run usar Workload Identity
- **Logging:** structured logging (JSON) para Cloud Logging compatibility
- **PDF size limit:** skip facturas >20MB — probablemente no son facturas reales

## Session Start Checklist

1. Leer `tasks/todo.md` para entender el estado actual
2. Leer `tasks/lessons.md` para no repetir errores
3. Verificar que el entorno virtual está activo: `which python`
4. Verificar que las dependencias están instaladas: `pip list | grep google-adk`

## Agent Usage Guide

| Situación | Agente |
|-----------|--------|
| Explorar APIs de Google (Gmail, Drive, Sheets) | `researcher` |
| Implementar tools o services | `coder` |
| Verificar contratos entre tools y agent | `api-contract-checker` |
| Revisar código antes de commit | `reviewer` |
| Investigar error de Google API | `root-cause-analyzer` |
| Setup de Cloud Run / Cloud Scheduler | `researcher` → `coder` |

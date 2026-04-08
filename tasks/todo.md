# TODO — Agent Invoices

## Phase 1: Project Setup ✅
- [x] Inicializar pyproject.toml con dependencias (google-adk, google-api-python-client, google-auth, etc.)
- [x] Crear .env.example y .gitignore
- [x] Crear config.py con Pydantic Settings para todas las env vars
- [x] Setup google_auth.py — Service Account + Domain-Wide Delegation helper
- [ ] Inicializar git repo

## Phase 2: Core Tools ✅
- [x] Implementar `tools/gmail.py` — scan_mailboxes: listar emails con adjuntos PDF desde last_checked
- [x] Implementar `services/extraction.py` — extraer datos de factura via Gemini Vision (vendor, amount, date)
- [x] Implementar `tools/classifier.py` — clasificación por reglas + LLM fallback
- [x] Implementar `tools/drive.py` — upload_to_drive
- [x] Implementar `tools/gcs.py` — upload_to_gcs
- [x] Implementar `tools/sheets.py` — log_to_sheet (append row)
- [x] Implementar `tools/forward.py` — forward_invoice
- [x] Implementar `services/state.py` — Firestore last_checked per mailbox

## Phase 3: Agent Assembly ✅
- [x] Crear agent.py con root_agent, wiring de todas las tools
- [x] Escribir instruction prompt del agente (qué hacer, en qué orden, cómo manejar errores)
- [ ] Test local con `adk web` usando un buzón de prueba

## Phase 4: Testing ✅
- [x] Tests unitarios para classifier (reglas + fallback)
- [x] Tests unitarios para extraction (mock Gemini response)
- [x] Tests unitarios para todos los tools y services (118 tests, 100% passing)
- [ ] Test end-to-end: email con factura → Sheet row + Drive file

## Phase 5: Deploy
- [x] Crear Dockerfile
- [x] Crear cloudbuild.yaml
- [ ] Configurar Cloud Scheduler (cron cada hora)
- [ ] Deploy a Cloud Run
- [ ] Configurar Workload Identity (sin SA key en producción)
- [ ] Verificar en producción con factura real

## Phase 6: Frontend Dashboard
- [x] Paso 1: Scaffold Next.js en `frontend/`
- [x] Paso 2: Lib core (types, sheets, utils)
- [x] Paso 3: Componentes UI base (shadcn)
- [x] Paso 4: Layout y navegación (sidebar)
- [x] Paso 5: Route Handler /api/invoices
- [x] Paso 6: Tabla y filtros (TanStack Table)
- [x] Paso 7: Stats cards
- [x] Paso 8: Página Dashboard
- [x] Paso 9: Páginas por departamento
- [x] Paso 10: Docker + Railway config
- [x] Paso 11: Polish (responsive, metadata, empty states, 404)

## Phase 7: Dedup + Amount Validation
- [x] Paso 1: Validación de amount en pipeline (skip amount=0/null)
- [x] Paso 2: Dedup por contenido en Firestore (vendor|invoice_number|date|amount)
- [x] Paso 3: Columna message_id (J) en Sheet + parámetro en log_to_sheet
- [x] Paso 4: Frontend — messageId en types.ts + sheets.ts range A:J
- [x] Paso 5: Script dedup del Sheet (`scripts/dedup_sheet.py` — dry-run + --apply)
- [ ] Paso 6: Re-deploy pipeline
- [x] Tests: 48/48 passed (19 nuevos), frontend build OK

## Estado actual (2026-03-18)
Implementando dedup + amount validation. Frontend dashboard completo.
Backend completo. Pendiente: setup Google Workspace (DWD), credenciales reales, deploy.

## Verificación local
```bash
source .venv/bin/activate
pytest tests/ -v         # 118 passed
ruff check .             # no errors
mypy . --ignore-missing-imports  # no errors
```

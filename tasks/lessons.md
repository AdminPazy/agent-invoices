# Lessons Learned — Agent Invoices

(Se actualiza después de cada corrección del usuario)

---

## 1. Secret volume montado en `/app` oculta el código

**Regla:** Nunca montar un secret volume en `/app` (ni en ningún directorio que contenga código).
**Why:** Cloud Run monta el volumen como overlay, reemplazando todo el contenido del directorio. `python run_agent.py` falla con "No such file or directory" aunque el fichero esté en la imagen.
**How to apply:** Siempre montar secrets en `/secrets` o `/config`. `.env` → `/config/.env`, SA key → `/secrets/sa-key.json`.

---

## 2. `InMemorySessionService.create_session` es async en ADK 1.27+

**Regla:** Usar `await session_service.create_session(...)` siempre.
**Why:** Sin `await`, `session` es un objeto coroutine y `.id` lanza `AttributeError: 'coroutine' object has no attribute 'id'`.
**How to apply:** En cualquier entrypoint no-interactivo, todos los métodos del session service deben llevar `await`.

---

## 3. El `.env` montado como volumen no llega a `os.environ`

**Regla:** Cargar explícitamente el `.env` con `load_dotenv()` al inicio de `run_agent.py`.
**Why:** Pydantic Settings lee `/config/.env` para sus propios campos, pero ADK y google-genai leen `os.environ` directamente. Sin `load_dotenv`, `GOOGLE_API_KEY` no está disponible.
**How to apply:**
```python
from dotenv import load_dotenv
load_dotenv("/config/.env", override=False)
load_dotenv(".env", override=False)
```

---

## 4. Docker en Apple Silicon: pinchar siempre el digest amd64

**Regla:** Usar `--platform linux/amd64` en el build y pinchar el digest específico de amd64 en el Cloud Run job.
**Why:** Sin `--platform`, el build produce arm64. Cloud Run corre en amd64. El tag `:latest` puede no resolverse al digest correcto.
**How to apply:**
```bash
docker build --no-cache --platform linux/amd64 -t <imagen>:latest .
AMD64=$(docker manifest inspect <imagen>:latest | python3 -c "import json,sys; [print(m['digest']) for m in json.load(sys.stdin)['manifests'] if m['platform']['architecture']=='amd64']")
gcloud run jobs update ... --image "<imagen>@${AMD64}"
```

---

## 5. Google Sheets: no usar nombre de pestaña en el range

**Regla:** Usar `"A:I"` en lugar de `"Sheet1!A:I"`.
**Why:** El nombre de la pestaña varía por locale (español → "Hoja 1"). Lanza `400 Unable to parse range: Sheet1`.
**How to apply:** `_SHEET_RANGE = "A:I"` — sin prefijo de nombre de hoja.

---

## 6. Drive con Service Account: scope `drive` + delegación obligatoria

**Regla:** SA accounts tienen 0 quota de Drive. Siempre delegar a un usuario real y usar scope `drive` (no `drive.file`).
**Why:** Sin delegación → `storageQuotaExceeded`. Scope `drive.file` no permite acceder a carpetas existentes.
**How to apply:** `DRIVE_DELEGATED_USER=admin@dominio.com` en `.env` y autorizar el scope en Google Workspace Admin Console → DWD.

---

## 7. Firestore debe crearse antes del primer deploy

**Regla:** Crear la base de datos Firestore en el proyecto GCP antes de hacer el primer deploy.
**Why:** Si no existe, lanza `404 The database (default) does not exist` y falla el scan de todos los buzones.
**How to apply:**
```bash
gcloud firestore databases create --location=europe-west1 --project=<PROJECT_ID>
```

---

## 8. Cloud Build: `$COMMIT_SHA` vacío sin git repo

**Regla:** Usar `$BUILD_ID` en lugar de `$COMMIT_SHA` para tagear imágenes en `cloudbuild.yaml`.
**Why:** Si el proyecto no es un repo git (o se sube con `gcloud builds submit` sin info de git), `$COMMIT_SHA` queda vacío y el tag de imagen termina en `:` → `INVALID_ARGUMENT: invalid image name`.
**How to apply:** `$BUILD_ID` siempre existe en Cloud Build, independientemente de git.

---

## 9. Cloud Run: no montar dos secrets en el mismo directorio

**Regla:** Cada secret volume-mounted debe ir en un directorio distinto.
**Why:** Cloud Run no permite montar dos secrets en el mismo path. Error: `Cannot update secret at [/secrets/.env] because a different secret is already mounted in the same directory`.
**How to apply:** SA key → `/secrets/sa-key.json`, `.env` → `/config/.env`. Si cambias paths, primero ejecutar `gcloud run jobs update <job> --clear-secrets` para limpiar mounts anteriores.

---

## 10. Cloud Run `--set-secrets`: sintaxis correcta

**Regla:** Para env vars: `ENV_NAME=SECRET:VERSION`. Para archivos: `/path/file=SECRET:VERSION`.
**Why:** Mezclar formatos (ej: `ENV=SECRET:VERSION:/path`) lanza `ValueError: Invalid secret spec`.
**How to apply:** Separar env vars de volume mounts. El path de la env var que apunta al archivo montado va en `--set-env-vars`, no en `--set-secrets`.

---

## 11. Gmail API: paginar siempre `messages.list()`

**Regla:** Siempre consumir `nextPageToken` en un loop al llamar `messages().list()`.
**Why:** Sin paginación, solo se obtiene la primera página (max 100 mensajes). Buzones con muchos emails quedan truncados silenciosamente.
**How to apply:** Loop con `maxResults=500` y `pageToken` hasta que `nextPageToken` sea `None`.

---

## 12. Si `GOOGLE_API_KEY` ya está en el `.env` montado, no crear un secret aparte

**Regla:** No duplicar secrets que ya vienen dentro del `.env`.
**Why:** Simplifica la config y evita errores de secret inexistente en `--set-secrets`.
**How to apply:** Verificar qué variables están en el `.env` antes de agregarlas como secrets individuales.

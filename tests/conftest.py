"""Shared test fixtures for agent_invoices tests."""

import os

# Set env vars BEFORE any application imports (settings is instantiated at import time)
_TEST_ENV = {
    "GOOGLE_CLOUD_PROJECT": "test-project",
    "GOOGLE_CLOUD_REGION": "us-central1",
    "MONITORED_MAILBOXES": "test@example.com",
    "DRIVE_FOLDER_ID": "test-folder-id",
    "GCS_BUCKET_NAME": "test-bucket",
    "SHEETS_SPREADSHEET_ID": "test-sheet-id",
    "FORWARD_TO_EMAIL": "forward@example.com",
    "FIRESTORE_COLLECTION": "test_state",
    "CLASSIFICATION_RULES": '{"google ads": "marketing"}',
    "GOOGLE_GENAI_USE_VERTEXAI": "False",
}

for _key, _value in _TEST_ENV.items():
    os.environ.setdefault(_key, _value)

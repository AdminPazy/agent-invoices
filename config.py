"""Application settings loaded from environment variables."""

import json
from functools import cached_property

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=[".env", "/config/.env"],
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Google Cloud
    google_cloud_project: str
    google_cloud_region: str = "us-central1"
    google_application_credentials: str = ""

    # Mailboxes (comma-separated string)
    monitored_mailboxes: str = ""

    @field_validator("monitored_mailboxes")
    @classmethod
    def mailboxes_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("MONITORED_MAILBOXES must not be empty")
        return v

    # Google Drive
    drive_folder_id: str

    # Cloud Storage
    gcs_bucket_name: str

    # Google Sheets
    sheets_spreadsheet_id: str

    # Forwarding
    forward_to_email: str

    # Drive delegation — real user to impersonate so uploaded files are
    # owned by them (SA accounts have 0 storage quota)
    drive_delegated_user: str = ""

    # Classification (JSON string)
    classification_rules: str = "{}"

    # Firestore
    firestore_collection: str = "agent_invoices_state"

    @cached_property
    def mailbox_list(self) -> list[str]:
        return [m.strip() for m in self.monitored_mailboxes.split(",") if m.strip()]

    @cached_property
    def rules_dict(self) -> dict[str, str]:
        return json.loads(self.classification_rules) if self.classification_rules else {}


settings = Settings()  # type: ignore[call-arg]

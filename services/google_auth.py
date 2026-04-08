"""Google API authentication using Service Account with Domain-Wide Delegation."""

import logging
from typing import Any

from google.oauth2 import service_account
from googleapiclient.discovery import Resource, build

from config import settings

logger = logging.getLogger(__name__)

# Scopes required by the agent across all Google APIs
SCOPES: list[str] = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/drive.file",
    "https://www.googleapis.com/auth/spreadsheets",
]

# Scopes used only for Gmail (delegated access)
GMAIL_SCOPES: list[str] = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.modify",
]

# Scopes used for Drive — full drive scope required to upload into existing
# shared folders that belong to the delegated user or a Shared Drive.
DRIVE_SCOPES: list[str] = [
    "https://www.googleapis.com/auth/drive",
]

SHEETS_SCOPES: list[str] = [
    "https://www.googleapis.com/auth/spreadsheets",
]


def get_delegated_credentials(subject_email: str) -> Any:
    """Load Service Account credentials and delegate them to impersonate subject_email.

    When GOOGLE_APPLICATION_CREDENTIALS is set in settings, credentials are loaded
    from that file. Otherwise, Application Default Credentials (ADC) are used and
    converted to a delegated SA credential.

    Args:
        subject_email: The email address of the mailbox to impersonate.

    Returns:
        Delegated service account credentials scoped for Gmail.

    Raises:
        FileNotFoundError: If the credentials file path is set but the file does not exist.
        ValueError: If the credentials file cannot be parsed as a service account key.
    """
    credentials_path = settings.google_application_credentials

    if credentials_path:
        import os

        if not os.path.isfile(credentials_path):
            raise FileNotFoundError(
                f"Service account credentials file not found: {credentials_path}"
            )

        logger.info(
            "Loading service account credentials from file",
            extra={"credentials_path": credentials_path, "subject_email": subject_email},
        )

        try:
            credentials = service_account.Credentials.from_service_account_file(
                credentials_path,
                scopes=GMAIL_SCOPES,
                subject=subject_email,
            )
        except (ValueError, KeyError) as exc:
            raise ValueError(
                f"Failed to parse service account credentials file '{credentials_path}': {exc}"
            ) from exc
    else:
        # Fall back to Application Default Credentials with domain-wide delegation.
        # In Cloud Run this resolves to the attached service account via Workload Identity.
        import google.auth

        logger.info(
            "Loading Application Default Credentials with delegation",
            extra={"subject_email": subject_email},
        )

        base_credentials, _ = google.auth.default(scopes=GMAIL_SCOPES)

        # ADC on a SA supports with_subject() for delegation
        if not hasattr(base_credentials, "with_subject"):
            raise ValueError(
                "Application Default Credentials do not support domain-wide delegation. "
                "Ensure the principal is a Service Account with DWD enabled."
            )

        credentials = base_credentials.with_subject(subject_email)

    return credentials


def get_gmail_service(mailbox: str) -> Resource:
    """Build a Gmail API v1 service resource delegated to the given mailbox.

    Args:
        mailbox: The Gmail address to impersonate (must be within the Workspace domain).

    Returns:
        An authenticated Gmail API Resource for the given mailbox.

    Raises:
        FileNotFoundError: If the credentials file is configured but missing.
        ValueError: If credentials cannot be loaded or do not support delegation.
    """
    credentials = get_delegated_credentials(subject_email=mailbox)

    logger.info(
        "Building Gmail service",
        extra={"mailbox": mailbox},
    )

    return build("gmail", "v1", credentials=credentials, cache_discovery=False)


def _get_sa_credentials(scopes: list[str]) -> Any:
    """Load SA credentials directly (no delegation) for Drive/Sheets access.

    Args:
        scopes: OAuth scopes to request.

    Returns:
        Service account credentials (or ADC) restricted to the given scopes.

    Raises:
        FileNotFoundError: If the credentials file is configured but missing.
        ValueError: If the credentials file cannot be parsed.
    """
    credentials_path = settings.google_application_credentials

    if credentials_path:
        import os

        if not os.path.isfile(credentials_path):
            raise FileNotFoundError(
                f"Service account credentials file not found: {credentials_path}"
            )

        try:
            credentials = service_account.Credentials.from_service_account_file(
                credentials_path,
                scopes=scopes,
            )
        except (ValueError, KeyError) as exc:
            raise ValueError(
                f"Failed to parse service account credentials file '{credentials_path}': {exc}"
            ) from exc
    else:
        import google.auth

        credentials, _ = google.auth.default(scopes=scopes)

    return credentials


def get_drive_service() -> Resource:
    """Build a Google Drive API v3 service resource.

    If DRIVE_DELEGATED_USER is configured, the SA impersonates that user so
    uploaded files are owned by a real account (SA accounts have 0 Drive
    storage quota). Otherwise, falls back to direct SA credentials.

    Returns:
        An authenticated Drive API Resource.

    Raises:
        FileNotFoundError: If the credentials file is configured but missing.
        ValueError: If credentials cannot be loaded.
    """
    subject = settings.drive_delegated_user

    if subject:
        credentials_path = settings.google_application_credentials
        if credentials_path:
            import os

            if not os.path.isfile(credentials_path):
                raise FileNotFoundError(
                    f"Service account credentials file not found: {credentials_path}"
                )
            credentials = service_account.Credentials.from_service_account_file(
                credentials_path,
                scopes=DRIVE_SCOPES,
                subject=subject,
            )
        else:
            import google.auth

            base_credentials, _ = google.auth.default(scopes=DRIVE_SCOPES)
            credentials = base_credentials.with_subject(subject)

        logger.info("Building Drive service with delegation", extra={"subject": subject})
    else:
        credentials = _get_sa_credentials(scopes=DRIVE_SCOPES)
        logger.info("Building Drive service")

    return build("drive", "v3", credentials=credentials, cache_discovery=False)


def get_sheets_service() -> Resource:
    """Build a Google Sheets API v4 service resource using SA credentials directly.

    The SA must have editor access to the target spreadsheet.

    Returns:
        An authenticated Sheets API Resource.

    Raises:
        FileNotFoundError: If the credentials file is configured but missing.
        ValueError: If credentials cannot be loaded.
    """
    credentials = _get_sa_credentials(scopes=SHEETS_SCOPES)

    logger.info("Building Sheets service")

    return build("sheets", "v4", credentials=credentials, cache_discovery=False)

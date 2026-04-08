"""Tests for services/google_auth.py — credential loading and service building."""

from unittest.mock import MagicMock, patch

import pytest

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

FAKE_SA_FILE = "/fake/path/service_account.json"
TEST_MAILBOX = "billing@example.com"


def _make_mock_sa_credentials(
    *,
    supports_delegation: bool = True,
) -> MagicMock:
    """Return a mock that mimics google.oauth2.service_account.Credentials."""
    creds = MagicMock()
    if supports_delegation:
        delegated = MagicMock()
        creds.with_subject.return_value = delegated
    else:
        del creds.with_subject  # make hasattr() return False
    return creds


# ---------------------------------------------------------------------------
# get_delegated_credentials — file path set
# ---------------------------------------------------------------------------


class TestGetDelegatedCredentialsFromFile:
    """Tests when GOOGLE_APPLICATION_CREDENTIALS points to a file."""

    def test_loads_credentials_from_file(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", FAKE_SA_FILE)

        mock_creds = _make_mock_sa_credentials()

        with (
            patch("os.path.isfile", return_value=True),
            patch(
                "services.google_auth.service_account.Credentials.from_service_account_file",
                return_value=mock_creds,
            ) as mock_from_file,
        ):
            # Re-import to pick up the new env var via settings reload
            import importlib

            import services.google_auth as auth_module

            importlib.reload(auth_module)

            # Patch settings on the reloaded module
            auth_module.settings.google_application_credentials = FAKE_SA_FILE

            result = auth_module.get_delegated_credentials(subject_email=TEST_MAILBOX)

        mock_from_file.assert_called_once_with(
            FAKE_SA_FILE,
            scopes=auth_module.GMAIL_SCOPES,
            subject=TEST_MAILBOX,
        )
        assert result is mock_creds

    def test_raises_file_not_found_when_file_missing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import services.google_auth as auth_module

        auth_module.settings.google_application_credentials = FAKE_SA_FILE

        with patch("os.path.isfile", return_value=False):
            with pytest.raises(FileNotFoundError, match="not found"):
                auth_module.get_delegated_credentials(subject_email=TEST_MAILBOX)

    def test_raises_value_error_on_bad_credentials_file(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import services.google_auth as auth_module

        auth_module.settings.google_application_credentials = FAKE_SA_FILE

        with (
            patch("os.path.isfile", return_value=True),
            patch(
                "services.google_auth.service_account.Credentials.from_service_account_file",
                side_effect=ValueError("missing key"),
            ),
        ):
            with pytest.raises(ValueError, match="Failed to parse"):
                auth_module.get_delegated_credentials(subject_email=TEST_MAILBOX)


# ---------------------------------------------------------------------------
# get_delegated_credentials — ADC path
# ---------------------------------------------------------------------------


class TestGetDelegatedCredentialsFromADC:
    """Tests when GOOGLE_APPLICATION_CREDENTIALS is empty (uses ADC)."""

    def test_uses_adc_with_delegation(self) -> None:
        import services.google_auth as auth_module

        auth_module.settings.google_application_credentials = ""

        base_creds = _make_mock_sa_credentials(supports_delegation=True)
        delegated_creds = base_creds.with_subject.return_value

        with patch("google.auth.default", return_value=(base_creds, "test-project")):
            result = auth_module.get_delegated_credentials(subject_email=TEST_MAILBOX)

        base_creds.with_subject.assert_called_once_with(TEST_MAILBOX)
        assert result is delegated_creds

    def test_raises_value_error_when_adc_lacks_delegation(self) -> None:
        import services.google_auth as auth_module

        auth_module.settings.google_application_credentials = ""

        base_creds = _make_mock_sa_credentials(supports_delegation=False)

        with patch("google.auth.default", return_value=(base_creds, "test-project")):
            with pytest.raises(ValueError, match="do not support domain-wide delegation"):
                auth_module.get_delegated_credentials(subject_email=TEST_MAILBOX)


# ---------------------------------------------------------------------------
# get_gmail_service
# ---------------------------------------------------------------------------


class TestGetGmailService:
    """Tests for the Gmail service builder."""

    def test_builds_gmail_service(self) -> None:
        import services.google_auth as auth_module

        mock_creds = _make_mock_sa_credentials()
        mock_service = MagicMock()

        with (
            patch.object(
                auth_module, "get_delegated_credentials", return_value=mock_creds
            ) as mock_get_creds,
            patch("services.google_auth.build", return_value=mock_service) as mock_build,
        ):
            result = auth_module.get_gmail_service(mailbox=TEST_MAILBOX)

        mock_get_creds.assert_called_once_with(subject_email=TEST_MAILBOX)
        mock_build.assert_called_once_with(
            "gmail", "v1", credentials=mock_creds, cache_discovery=False
        )
        assert result is mock_service

    def test_propagates_file_not_found_from_delegated_credentials(self) -> None:
        import services.google_auth as auth_module

        with patch.object(
            auth_module,
            "get_delegated_credentials",
            side_effect=FileNotFoundError("not found"),
        ):
            with pytest.raises(FileNotFoundError):
                auth_module.get_gmail_service(mailbox=TEST_MAILBOX)


# ---------------------------------------------------------------------------
# get_drive_service
# ---------------------------------------------------------------------------


class TestGetDriveService:
    """Tests for the Drive service builder (no delegation)."""

    def test_builds_drive_service_from_file(self) -> None:
        import services.google_auth as auth_module

        auth_module.settings.google_application_credentials = FAKE_SA_FILE
        auth_module.settings.drive_delegated_user = ""  # no delegation path

        mock_creds = MagicMock()
        mock_service = MagicMock()

        with (
            patch("os.path.isfile", return_value=True),
            patch(
                "services.google_auth.service_account.Credentials.from_service_account_file",
                return_value=mock_creds,
            ) as mock_from_file,
            patch("services.google_auth.build", return_value=mock_service) as mock_build,
        ):
            result = auth_module.get_drive_service()

        mock_from_file.assert_called_once_with(
            FAKE_SA_FILE,
            scopes=auth_module.DRIVE_SCOPES,
        )
        mock_build.assert_called_once_with(
            "drive", "v3", credentials=mock_creds, cache_discovery=False
        )
        assert result is mock_service

    def test_builds_drive_service_from_adc(self) -> None:
        import services.google_auth as auth_module

        auth_module.settings.google_application_credentials = ""
        auth_module.settings.drive_delegated_user = ""  # no delegation path

        mock_creds = MagicMock()
        mock_service = MagicMock()

        with (
            patch("google.auth.default", return_value=(mock_creds, "test-project")),
            patch("services.google_auth.build", return_value=mock_service) as mock_build,
        ):
            result = auth_module.get_drive_service()

        mock_build.assert_called_once_with(
            "drive", "v3", credentials=mock_creds, cache_discovery=False
        )
        assert result is mock_service

    def test_raises_file_not_found_when_credentials_missing(self) -> None:
        import services.google_auth as auth_module

        auth_module.settings.google_application_credentials = FAKE_SA_FILE

        with patch("os.path.isfile", return_value=False):
            with pytest.raises(FileNotFoundError, match="not found"):
                auth_module.get_drive_service()


# ---------------------------------------------------------------------------
# get_sheets_service
# ---------------------------------------------------------------------------


class TestGetSheetsService:
    """Tests for the Sheets service builder (no delegation)."""

    def test_builds_sheets_service_from_file(self) -> None:
        import services.google_auth as auth_module

        auth_module.settings.google_application_credentials = FAKE_SA_FILE

        mock_creds = MagicMock()
        mock_service = MagicMock()

        with (
            patch("os.path.isfile", return_value=True),
            patch(
                "services.google_auth.service_account.Credentials.from_service_account_file",
                return_value=mock_creds,
            ) as mock_from_file,
            patch("services.google_auth.build", return_value=mock_service) as mock_build,
        ):
            result = auth_module.get_sheets_service()

        mock_from_file.assert_called_once_with(
            FAKE_SA_FILE,
            scopes=auth_module.SHEETS_SCOPES,
        )
        mock_build.assert_called_once_with(
            "sheets", "v4", credentials=mock_creds, cache_discovery=False
        )
        assert result is mock_service

    def test_builds_sheets_service_from_adc(self) -> None:
        import services.google_auth as auth_module

        auth_module.settings.google_application_credentials = ""

        mock_creds = MagicMock()
        mock_service = MagicMock()

        with (
            patch("google.auth.default", return_value=(mock_creds, "test-project")),
            patch("services.google_auth.build", return_value=mock_service) as mock_build,
        ):
            result = auth_module.get_sheets_service()

        mock_build.assert_called_once_with(
            "sheets", "v4", credentials=mock_creds, cache_discovery=False
        )
        assert result is mock_service

    def test_raises_value_error_on_bad_credentials_file(self) -> None:
        import services.google_auth as auth_module

        auth_module.settings.google_application_credentials = FAKE_SA_FILE

        with (
            patch("os.path.isfile", return_value=True),
            patch(
                "services.google_auth.service_account.Credentials.from_service_account_file",
                side_effect=KeyError("private_key"),
            ),
        ):
            with pytest.raises(ValueError, match="Failed to parse"):
                auth_module.get_sheets_service()

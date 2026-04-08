"""Tests for the invoice filtering tool."""

from unittest.mock import MagicMock

import pytest

from tools.filters import should_skip_invoice


@pytest.fixture
def ctx():
    return MagicMock()


# --- Funeral keywords ---

@pytest.mark.parametrize("vendor_name,description", [
    ("Funeraria San José", "servicio de entierro"),
    ("Pompas Fúnebres Madrid", "traslado y sepelio"),
    ("Normal Vendor", "funeral service"),
    ("Normal Vendor", "tanatorio zona norte"),
    ("Cremaciones Norte SL", "cremación de restos"),
    ("Normal Vendor", "servicio fúnebre completo"),
])
def test_skip_funeral_invoices(vendor_name, description, ctx):
    result = should_skip_invoice(vendor_name, description, "javier@pazy.es", ctx)
    assert result["skip"] is True
    assert "reason" in result


@pytest.mark.parametrize("vendor_name,description", [
    ("Google Ads", "advertising campaign Q1"),
    ("AWS", "cloud infrastructure"),
    ("Page Group", "HR recruitment services"),
    ("Dnest Digital", "web design and development"),
    ("SeQura", "payment services"),
])
def test_allow_normal_invoices(vendor_name, description, ctx):
    result = should_skip_invoice(vendor_name, description, "billing@company.com", ctx)
    assert result["skip"] is False
    assert "reason" not in result


def test_skip_is_case_insensitive(ctx):
    result = should_skip_invoice("FUNERARIA NORTE", "ENTIERRO", "javier@pazy.es", ctx)
    assert result["skip"] is True


def test_allow_invoice_from_other_mailbox_with_no_keywords(ctx):
    result = should_skip_invoice("Google Ads", "online advertising", "billing@company.com", ctx)
    assert result["skip"] is False


def test_skip_funeral_regardless_of_mailbox(ctx):
    """Funeral invoices are blocked no matter which mailbox they arrive from."""
    result = should_skip_invoice("Funeraria Central", "sepelio", "billing@company.com", ctx)
    assert result["skip"] is True

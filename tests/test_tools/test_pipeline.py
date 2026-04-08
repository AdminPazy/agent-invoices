"""Tests for the pipeline helper functions: _is_valid_amount and _build_dedup_key."""

from tools.pipeline import _build_dedup_key, _is_valid_amount


class TestIsValidAmount:
    def test_none_returns_false(self) -> None:
        """None is not a valid amount."""
        assert _is_valid_amount(None) is False

    def test_zero_string_returns_false(self) -> None:
        """'0' is not positive, so it is invalid."""
        assert _is_valid_amount("0") is False

    def test_zero_int_returns_false(self) -> None:
        """Integer 0 is not positive."""
        assert _is_valid_amount(0) is False

    def test_empty_string_returns_false(self) -> None:
        """Empty string raises ValueError internally and returns False."""
        assert _is_valid_amount("") is False

    def test_non_numeric_string_returns_false(self) -> None:
        """A non-numeric string cannot be converted to float."""
        assert _is_valid_amount("abc") is False

    def test_valid_float_string_returns_true(self) -> None:
        """A numeric string representing a positive value is valid."""
        assert _is_valid_amount("1250.00") is True

    def test_valid_integer_returns_true(self) -> None:
        """A positive integer is a valid amount."""
        assert _is_valid_amount(1250) is True

    def test_negative_string_returns_false(self) -> None:
        """A negative value is not a valid invoice amount."""
        assert _is_valid_amount("-5") is False

    def test_small_positive_float_returns_true(self) -> None:
        """Any value strictly greater than zero is valid, including very small amounts."""
        assert _is_valid_amount("0.01") is True


class TestBuildDedupKey:
    def test_basic_case_produces_pipe_separated_key(self) -> None:
        """Normal inputs produce a lowercase pipe-separated key."""
        key = _build_dedup_key(
            vendor="Acme Corp",
            invoice_number="INV-001",
            invoice_date="2024-01-15",
            amount="1500.00",
        )
        assert key == "acme corp|inv-001|2024-01-15|1500.00"

    def test_strips_whitespace_and_lowercases_vendor(self) -> None:
        """Leading/trailing whitespace is stripped and vendor is lowercased."""
        key = _build_dedup_key(
            vendor="  Google Ads  ",
            invoice_number="G-2024",
            invoice_date="2024-03-01",
            amount="2500.00",
        )
        assert key.startswith("google ads|")

    def test_none_invoice_number_becomes_empty_string(self) -> None:
        """None invoice_number is treated as an empty string, not the literal 'None'."""
        key = _build_dedup_key(
            vendor="Vendor SL",
            invoice_number=None,  # type: ignore[arg-type]
            invoice_date="2024-02-10",
            amount="300.00",
        )
        assert key == "vendor sl||2024-02-10|300.00"

    def test_empty_strings_produce_key_with_empty_segments(self) -> None:
        """Empty string inputs result in empty segments between pipes."""
        key = _build_dedup_key(
            vendor="",
            invoice_number="",
            invoice_date="",
            amount="",
        )
        assert key == "|||"

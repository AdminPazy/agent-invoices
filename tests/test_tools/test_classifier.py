"""Tests for the department classifier tool."""

import json
from unittest.mock import MagicMock, patch

import pytest

# ToolContext is only used as a pass-through parameter; we can pass None in tests
TOOL_CONTEXT = None  # type: ignore[assignment]


@pytest.fixture(autouse=True)
def _reload_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensure settings and its cached properties are re-evaluated with test env vars."""
    # The autouse fixture in conftest.py sets CLASSIFICATION_RULES already.
    # We clear the cached_property cache so rules_dict is rebuilt from the test env.
    import config

    config.settings.__dict__.pop("rules_dict", None)
    config.settings.__dict__.pop("mailbox_list", None)


class TestRuleBasedClassification:
    def test_rule_match_on_vendor_name_case_insensitive(self) -> None:
        """Rule keyword matched against vendor_name regardless of case."""
        from tools.classifier import classify_department

        # conftest sets CLASSIFICATION_RULES = '{"google ads": "marketing"}'
        result = classify_department(
            vendor_name="Google Ads Invoice",
            description="Monthly advertising spend",
            amount="2500.00",
            tool_context=TOOL_CONTEXT,
        )

        assert result["department"] == "marketing"
        assert result["method"] == "rule"
        assert result["confidence"] == 1.0

    def test_rule_match_on_description_case_insensitive(self) -> None:
        """Rule keyword matched against description when vendor name does not match."""
        from tools.classifier import classify_department

        result = classify_department(
            vendor_name="Acme Corp",
            description="Payment for Google Ads campaign Q1",
            amount="800.00",
            tool_context=TOOL_CONTEXT,
        )

        assert result["department"] == "marketing"
        assert result["method"] == "rule"
        assert result["confidence"] == 1.0

    def test_rule_match_is_case_insensitive_upper(self) -> None:
        """Rule matching is case-insensitive when vendor is uppercased."""
        import config

        # Patch rules_dict directly (settings is a singleton already instantiated)
        config.settings.__dict__["rules_dict"] = {"aws": "tecnología"}

        from tools.classifier import classify_department

        result = classify_department(
            vendor_name="AWS",
            description="Cloud infrastructure billing",
            amount="3200.00",
            tool_context=TOOL_CONTEXT,
        )

        # Restore
        config.settings.__dict__.pop("rules_dict", None)

        assert result["department"] == "tecnología"
        assert result["method"] == "rule"
        assert result["confidence"] == 1.0


class TestLLMFallbackClassification:
    def _make_llm_response(self, department: str, confidence: float) -> MagicMock:
        """Build a mock Gemini response object."""
        mock_response = MagicMock()
        mock_response.text = json.dumps({"department": department, "confidence": confidence})
        return mock_response

    def test_llm_fallback_when_no_rule_matches(self) -> None:
        """LLM is called when no rule keyword matches vendor or description."""
        from tools.classifier import classify_department

        mock_response = self._make_llm_response("Tecnología", 0.88)

        with patch("tools.classifier.genai.Client") as mock_client_cls:
            mock_client_cls.return_value.models.generate_content.return_value = mock_response

            result = classify_department(
                vendor_name="Unknown Vendor SRL",
                description="Software license renewal",
                amount="450.00",
                tool_context=TOOL_CONTEXT,
            )

        assert result["method"] == "llm"
        mock_client_cls.return_value.models.generate_content.assert_called_once()

    def test_llm_returns_valid_department(self) -> None:
        """LLM classification returns the department and confidence from the model."""
        from tools.classifier import classify_department

        mock_response = self._make_llm_response("Operaciones", 0.75)

        with patch("tools.classifier.genai.Client") as mock_client_cls:
            mock_client_cls.return_value.models.generate_content.return_value = mock_response

            result = classify_department(
                vendor_name="Logistics Partner SA",
                description="Freight and delivery services",
                amount="1200.50",
                tool_context=TOOL_CONTEXT,
            )

        assert result["department"] == "Operaciones"
        assert result["method"] == "llm"
        assert result["confidence"] == pytest.approx(0.75)

    def test_llm_error_returns_default_department(self) -> None:
        """When LLM raises an exception, fallback to Financiero with zero confidence."""
        from tools.classifier import classify_department

        with patch("tools.classifier.genai.Client") as mock_client_cls:
            mock_client_cls.return_value.models.generate_content.side_effect = RuntimeError(
                "API unavailable"
            )

            result = classify_department(
                vendor_name="Mystery Vendor",
                description="Unknown services",
                amount="99.99",
                tool_context=TOOL_CONTEXT,
            )

        assert result["department"] == "Financiero"
        assert result["method"] == "llm"
        assert result["confidence"] == 0.0

    def test_llm_invalid_department_falls_back_to_default(self) -> None:
        """When LLM returns an unrecognised department name, default to Financiero."""
        from tools.classifier import classify_department

        mock_response = self._make_llm_response("Recursos Humanos", 0.60)

        with patch("tools.classifier.genai.Client") as mock_client_cls:
            mock_client_cls.return_value.models.generate_content.return_value = mock_response

            result = classify_department(
                vendor_name="HR Services Ltd",
                description="Payroll consulting",
                amount="5000.00",
                tool_context=TOOL_CONTEXT,
            )

        assert result["department"] == "Financiero"
        assert result["method"] == "llm"

    def test_llm_confidence_is_clamped_to_valid_range(self) -> None:
        """Confidence values outside [0, 1] are clamped."""
        from tools.classifier import classify_department

        mock_response = MagicMock()
        mock_response.text = json.dumps({"department": "Marketing", "confidence": 1.5})

        with patch("tools.classifier.genai.Client") as mock_client_cls:
            mock_client_cls.return_value.models.generate_content.return_value = mock_response

            result = classify_department(
                vendor_name="Ad Agency",
                description="Campaign management fee",
                amount="3000.00",
                tool_context=TOOL_CONTEXT,
            )

        assert result["confidence"] <= 1.0
        assert result["confidence"] >= 0.0

    def test_llm_prompt_contains_vendor_and_description(self) -> None:
        """The prompt passed to Gemini includes vendor name and description."""
        from tools.classifier import classify_department

        mock_response = self._make_llm_response("Tecnología", 0.9)

        with patch("tools.classifier.genai.Client") as mock_client_cls:
            mock_generate = mock_client_cls.return_value.models.generate_content
            mock_generate.return_value = mock_response

            classify_department(
                vendor_name="CloudFlare Inc",
                description="CDN and security services",
                amount="200.00",
                tool_context=TOOL_CONTEXT,
            )

        call_kwargs = mock_generate.call_args
        prompt = call_kwargs.kwargs.get("contents") or call_kwargs.args[1]
        assert "CloudFlare Inc" in prompt
        assert "CDN and security services" in prompt

"""Tests for policy PDF fact extraction."""
from __future__ import annotations

from io import BytesIO
import json
import os
from pathlib import Path

import pymupdf as fitz
import pytest

import extractor


def _policy_pdf(path: Path) -> Path:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "Example Motor Insurance Policy")
    page.insert_text((72, 100), "Insurer: Example Test Insurance Ltd")
    page.insert_text((72, 128), "No optional add-ons selected")
    page.insert_text((72, 156), "Manufacturing date: 0001-01-01")
    document.save(path)
    document.close()
    return path


def _payload() -> dict:
    return {
        "facts": {
            "insurer": "Example Test Insurance Ltd",
            "previous_insurer": None,
            "vehicle_class": None,
            "policy_type": None,
            "make": None,
            "model": None,
            "fuel": None,
            "registration_number": None,
            "rto_location": None,
            "cc": None,
            "seating_capacity": None,
            "mfg_year": "0001-01-01",
            "reg_year": None,
            "policy_start": None,
            "policy_end": None,
            "ncb_percent": None,
            "previous_ncb_percent": None,
            "is_brand_new": None,
            "addons": [],
            "premium": {
                "od_basic": None,
                "od_net": None,
                "add_on_total": None,
                "tp_basic": None,
                "tp_net": None,
                "gst_total": None,
                "final_premium": None,
            },
        },
        "evidence": [
            {
                "field": "insurer",
                "page": 1,
                "text": "Insurer: Example Test Insurance Ltd",
            },
        ],
        "flags": [],
    }


def test_extract_policy_validates_mocked_structured_response(tmp_path, monkeypatch):
    pdf_path = _policy_pdf(tmp_path / "policy.pdf")
    calls = []

    def fake_call(messages, config):
        calls.append((messages, config))
        return json.dumps(_payload())

    monkeypatch.setenv("EXTRACTOR_LLM_MODEL", "gemini-test-model")
    monkeypatch.setenv("EXTRACTOR_LLM_API_KEY", "test-key")
    monkeypatch.setattr(extractor, "_call_llm", fake_call)

    result = extractor.extract_policy(pdf_path)

    assert result["facts"]["insurer"] == "Example Test Insurance Ltd"
    assert result["facts"]["mfg_year"] is None
    assert result["facts"]["premium"] == _payload()["facts"]["premium"]
    assert {
        entry["field"]: {"page": entry["page"], "text": entry["text"]}
        for entry in result["evidence"]
    }["insurer"] == {
        "page": 1,
        "text": "Insurer: Example Test Insurance Ltd",
    }
    assert isinstance(result["evidence"], list)
    assert result["flags"] == ["mfg_year_invalid", "fuel_not_stated"]
    assert len(calls) == 1
    assert calls[0][1].model == "gemini-test-model"
    assert "POLICY PAGE 1" in calls[0][0][1]["content"][0]["text"]


def test_extract_policy_accepts_in_memory_pdf(tmp_path, monkeypatch):
    pdf_path = _policy_pdf(tmp_path / "policy.pdf")
    monkeypatch.setenv("EXTRACTOR_LLM_MODEL", "gemini-test-model")
    monkeypatch.setattr(
        extractor,
        "_call_llm",
        lambda messages, config: json.dumps(_payload()),
    )

    result = extractor.extract(BytesIO(pdf_path.read_bytes()))

    assert result["facts"]["insurer"] == "Example Test Insurance Ltd"


def test_llm_config_loads_root_env_without_overriding_process_environment(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "GEMINI_MODEL=dotenv-model\n"
        "EXTRACTOR_LLM_API_KEY=dotenv-key\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(extractor, "PROJECT_ROOT", tmp_path)
    for name in (
        "EXTRACTOR_LLM_MODEL",
        "EXTRACTOR_LLM_API_KEY",
        "GEMINI_MODEL",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "LLM_MODEL",
        "LLM_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)

    dotenv_config = extractor._load_config()
    assert dotenv_config.model == "dotenv-model"
    assert dotenv_config.api_key == "dotenv-key"

    monkeypatch.setenv("EXTRACTOR_LLM_API_KEY", "platform-key")
    assert extractor._load_config().api_key == "platform-key"
    env_file.write_text("GEMINI_MODEL=dotenv-model\n", encoding="utf-8")
    monkeypatch.delenv("EXTRACTOR_LLM_API_KEY")
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-platform-key")
    assert extractor._load_config().api_key == "gemini-platform-key"
    assert extractor._load_config().model == "dotenv-model"


def test_call_llm_uses_gemini_structured_output_and_image_parts(monkeypatch):
    from google import genai

    calls = {}

    class FakeModels:
        def generate_content(self, **kwargs):
            calls.update(kwargs)
            return "response"

    class FakeClient:
        def __init__(self, *, api_key):
            calls["api_key"] = api_key
            self.models = FakeModels()

    monkeypatch.setattr(genai, "Client", FakeClient)
    page_image = "data:image/png;base64,aGVsbG8="
    response = extractor._call_llm(
        [
            {"role": "system", "content": "Extract facts."},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Policy page"},
                    {"type": "image_url", "image_url": {"url": page_image}},
                ],
            },
        ],
        extractor._LLMConfig(model="gemini-test-model", api_key="gemini-key"),
    )

    assert response == "response"
    assert calls["api_key"] == "gemini-key"
    assert calls["model"] == "gemini-test-model"
    assert calls["config"].temperature == 0
    assert calls["config"].response_mime_type == "application/json"
    assert calls["config"].response_schema is extractor.ExtractionResponse
    assert calls["config"].system_instruction == "Extract facts."
    assert calls["contents"].parts[0].text == "Policy page"
    assert calls["contents"].parts[1].inline_data.data == b"hello"


def test_gemini_response_schema_supports_is_brand_new_literal():
    from google.genai import _transformers

    schema = extractor.ExtractionResponse.model_json_schema()
    definitions = schema.pop("$defs", {})
    _transformers.process_schema(schema, client=None, defs=definitions)

    brand_new_schema = schema["properties"]["facts"]["properties"]["is_brand_new"]
    assert brand_new_schema["type"] == "boolean"
    flag_schema = schema["properties"]["flags"]["items"]
    assert {item.get("type") for item in flag_schema["anyOf"]} == {
        "string",
        "object",
    }
    with pytest.raises(ValueError, match="is_brand_new must be true or null"):
        extractor.Facts.model_validate(
            {
                **_payload()["facts"],
                "is_brand_new": False,
            }
        )


def test_missing_evidence_adds_flag_without_rejecting_extraction(tmp_path, monkeypatch):
    pdf_path = _policy_pdf(tmp_path / "policy.pdf")
    payload = _payload()
    payload["evidence"] = [
        item for item in payload["evidence"] if item["field"] != "insurer"
    ]
    calls = []

    def fake_call(messages, config):
        calls.append(messages)
        return json.dumps(payload)

    monkeypatch.setenv("EXTRACTOR_LLM_MODEL", "gemini-test-model")
    monkeypatch.setattr(extractor, "_call_llm", fake_call)

    result = extractor.extract_policy(pdf_path)

    assert len(calls) == 1
    assert result["facts"]["insurer"] == "Example Test Insurance Ltd"
    assert {
        "type": "missing_evidence",
        "fields": ["insurer"],
    } in result["flags"]


@pytest.mark.parametrize(
    "bad_evidence",
    [
        {"field": "unknown_field", "page": 1, "text": "unsupported"},
        {"field": "insurer", "page": 1, "text": "duplicate"},
    ],
)
def test_unknown_or_duplicate_evidence_still_fails(bad_evidence):
    payload = _payload()
    payload["evidence"].append(bad_evidence)

    with pytest.raises(ValueError, match="Evidence fields mismatch"):
        extractor.ExtractionResponse.model_validate(payload)


def test_extraction_schema_ignores_extra_fields():
    payload = _payload()
    payload["unexpected"] = "ignored"
    payload["facts"]["unexpected"] = "ignored"
    payload["evidence"][0]["unexpected"] = "ignored"

    result = extractor.ExtractionResponse.model_validate(payload)

    assert result.facts.insurer == "Example Test Insurance Ltd"


def test_invalid_mocked_response_is_retried_once(tmp_path, monkeypatch):
    pdf_path = _policy_pdf(tmp_path / "policy.pdf")
    invalid = _payload()
    invalid["evidence"].append(
        {"field": "unknown_field", "page": 1, "text": "unsupported"}
    )
    responses = [json.dumps(invalid), json.dumps(_payload())]
    messages = []

    def fake_call(prompt, config):
        messages.append(prompt)
        return responses.pop(0)

    monkeypatch.setenv("EXTRACTOR_LLM_MODEL", "gemini-test-model")
    monkeypatch.setattr(extractor, "_call_llm", fake_call)

    result = extractor.extract_policy(pdf_path)

    assert result["facts"]["insurer"] == "Example Test Insurance Ltd"
    assert len(messages) == 2
    assert "failed schema validation" in messages[1][1]["content"][-1]["text"]


def test_invalid_gemini_response_is_logged_with_validation_details(tmp_path, monkeypatch, caplog):
    pdf_path = _policy_pdf(tmp_path / "policy.pdf")
    invalid = _payload()
    invalid["evidence"].append(
        {"field": "unknown_field", "page": 1, "text": "unsupported"}
    )
    monkeypatch.setenv("EXTRACTOR_LLM_MODEL", "gemini-test-model")
    monkeypatch.setenv("EXTRACTOR_LOG_LLM_RESPONSE", "true")
    monkeypatch.setattr(extractor, "_call_llm", lambda messages, config: json.dumps(invalid))

    with pytest.raises(extractor.ExtractionError, match="failed schema/evidence validation"):
        extractor.extract_policy(pdf_path)

    logs = caplog.text
    assert "Gemini response failed schema/evidence validation" in logs
    assert "attempt 1/2" in logs
    assert "response=" in logs
    assert "Example Test Insurance Ltd" in logs
    assert "Traceback" in logs


def test_gemini_request_exception_is_logged_as_provider_failure(tmp_path, monkeypatch, caplog):
    pdf_path = _policy_pdf(tmp_path / "policy.pdf")
    monkeypatch.setenv("EXTRACTOR_LLM_MODEL", "gemini-test-model")

    def fail_request(messages, config):
        raise RuntimeError("Gemini service unavailable")

    monkeypatch.setattr(extractor, "_call_llm", fail_request)

    with pytest.raises(extractor.ExtractionError, match="Gemini API request failed"):
        extractor.extract_policy(pdf_path)

    assert "Gemini API request failed (model=gemini-test-model, attempt=1/2)" in caplog.text
    assert "Gemini service unavailable" in caplog.text
    assert "Traceback" in caplog.text


def test_image_only_pdf_page_is_rendered_for_vision(tmp_path):
    document = fitz.open()
    document.new_page()
    pdf_path = tmp_path / "scanned-policy.pdf"
    document.save(pdf_path)
    document.close()

    pages = extractor._read_pages(pdf_path)

    assert len(pages) == 1
    assert pages[0].text == ""
    assert pages[0].image_data_uri.startswith("data:image/png;base64,")


_SAMPLES_DIR = Path(__file__).parent.parent / "samples"
_POLICY_TYPES = {
    "go_digit_satp": "standalone_tp",
    "tata_aig_satp": "standalone_tp",
    "reliance_comprehensive": "comprehensive",
    "hdfc_ergo_comprehensive": "comprehensive",
}


def _expected_facts(name: str) -> dict:
    source = json.loads((_SAMPLES_DIR / f"{name}.json").read_text(encoding="utf-8"))
    source_premium = source.get("premium", {})
    mfg_year = source.get("mfg_year")
    if isinstance(mfg_year, str):
        mfg_year = int(mfg_year[:4]) if mfg_year[:4].isdigit() else None
        if mfg_year is not None and mfg_year < 1886:
            mfg_year = None

    return {
        "insurer": source.get("insurer"),
        "previous_insurer": source.get("previous_insurer"),
        "vehicle_class": source.get("vehicle_class"),
        "policy_type": _POLICY_TYPES[name],
        "make": source.get("make"),
        "model": "ZEN ESTILO LXI CNG" if name == "tata_aig_satp" else source.get("model"),
        "fuel": source.get("fuel"),
        "registration_number": source.get("registration_number"),
        "rto_location": source.get("rto_location"),
        "cc": source.get("cc"),
        "seating_capacity": source.get("seating_capacity"),
        "mfg_year": mfg_year,
        "reg_year": source.get("reg_year"),
        "policy_start": source.get("policy_start"),
        "policy_end": source.get("policy_end"),
        "ncb_percent": source.get("ncb_percent"),
        "previous_ncb_percent": 25 if name == "hdfc_ergo_comprehensive" else None,
        "is_brand_new": source.get("is_brand_new"),
        "addons": source.get("addons", []),
        "premium": {
            "od_basic": source_premium.get("od_basic"),
            "od_net": source_premium.get("od_net"),
            "add_on_total": source_premium.get("add_on_total"),
            "tp_basic": source_premium.get("tp_basic"),
            "tp_net": source_premium.get("tp_net"),
            "gst_total": source_premium.get(
                "gst_total", source_premium.get("gst", source_premium.get("igst"))
            ),
            "final_premium": source_premium.get(
                "final_premium", source_premium.get("final")
            ),
        },
    }


@pytest.mark.parametrize("name", tuple(_POLICY_TYPES))
def test_real_policy_pdfs_when_configured(name):
    if not any(
        os.getenv(name)
        for name in ("EXTRACTOR_LLM_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY")
    ):
        pytest.skip("Set GEMINI_API_KEY to run real Gemini extraction tests.")

    configured_path = os.getenv(f"EXTRACTOR_SAMPLE_{name.upper()}_PDF")
    pdf_path = Path(configured_path) if configured_path else _SAMPLES_DIR / f"{name}.pdf"
    if not pdf_path.is_file():
        pytest.skip(f"Sample policy PDF is not available: {pdf_path}")

    result = extractor.extract_policy(pdf_path)

    assert result["facts"] == _expected_facts(name)
    expected_flags = {
        "go_digit_satp": {"mfg_year_invalid"},
        "tata_aig_satp": set(),
        "reliance_comprehensive": {"fuel_not_stated"},
        "hdfc_ergo_comprehensive": {"fuel_not_stated"},
    }
    assert expected_flags[name].issubset(result["flags"])
    for field, value in result["facts"].items():
        evidence_fields = {item["field"] for item in result["evidence"]}
        if field == "premium":
            for premium_field, premium_value in value.items():
                if premium_value is not None:
                    assert f"premium.{premium_field}" in evidence_fields
        elif value is not None:
            assert field in evidence_fields

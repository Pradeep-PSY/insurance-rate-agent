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
        "evidence": {
            "insurer": {
                "page": 1,
                "text": "Insurer: Example Test Insurance Ltd",
            },
            "addons": {
                "page": 1,
                "text": "No optional add-ons selected",
            },
            "mfg_year": {
                "page": 1,
                "text": "Manufacturing date: 0001-01-01",
            },
        },
        "flags": [],
    }


def test_extract_policy_validates_mocked_structured_response(tmp_path, monkeypatch):
    pdf_path = _policy_pdf(tmp_path / "policy.pdf")
    calls = []

    def fake_call(messages, config):
        calls.append((messages, config))
        return json.dumps(_payload())

    monkeypatch.setenv("EXTRACTOR_LLM_PROVIDER", "test-provider")
    monkeypatch.setenv("EXTRACTOR_LLM_MODEL", "test-model")
    monkeypatch.setenv("EXTRACTOR_LLM_API_KEY", "test-key")
    monkeypatch.setattr(extractor, "_call_llm", fake_call)

    result = extractor.extract_policy(pdf_path)

    assert result["facts"]["insurer"] == "Example Test Insurance Ltd"
    assert result["facts"]["mfg_year"] is None
    assert result["facts"]["premium"] == _payload()["facts"]["premium"]
    assert result["evidence"]["insurer"] == {
        "page": 1,
        "text": "Insurer: Example Test Insurance Ltd",
    }
    assert result["flags"] == ["mfg_year_invalid", "fuel_not_stated"]
    assert len(calls) == 1
    assert calls[0][1].model == "test-provider/test-model"
    assert "POLICY PAGE 1" in calls[0][0][1]["content"][0]["text"]


def test_extract_policy_accepts_in_memory_pdf(tmp_path, monkeypatch):
    pdf_path = _policy_pdf(tmp_path / "policy.pdf")
    monkeypatch.setenv("EXTRACTOR_LLM_PROVIDER", "test-provider")
    monkeypatch.setenv("EXTRACTOR_LLM_MODEL", "test-model")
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
        "EXTRACTOR_LLM_PROVIDER=dotenv-provider\n"
        "EXTRACTOR_LLM_MODEL=dotenv-model\n"
        "EXTRACTOR_LLM_API_KEY=dotenv-key\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(extractor, "PROJECT_ROOT", tmp_path)
    for name in (
        "EXTRACTOR_LLM_PROVIDER",
        "EXTRACTOR_LLM_MODEL",
        "EXTRACTOR_LLM_API_KEY",
        "LLM_MODEL",
        "LLM_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)

    dotenv_config = extractor._load_config()
    assert dotenv_config.model == "dotenv-provider/dotenv-model"
    assert dotenv_config.api_key == "dotenv-key"

    monkeypatch.setenv("EXTRACTOR_LLM_API_KEY", "platform-key")
    assert extractor._load_config().api_key == "platform-key"


def test_invalid_mocked_response_is_retried_once(tmp_path, monkeypatch):
    pdf_path = _policy_pdf(tmp_path / "policy.pdf")
    invalid = _payload()
    invalid["evidence"].pop("insurer")
    responses = [json.dumps(invalid), json.dumps(_payload())]
    messages = []

    def fake_call(prompt, config):
        messages.append(prompt)
        return responses.pop(0)

    monkeypatch.setenv("EXTRACTOR_LLM_PROVIDER", "test-provider")
    monkeypatch.setenv("EXTRACTOR_LLM_MODEL", "test-model")
    monkeypatch.setattr(extractor, "_call_llm", fake_call)

    result = extractor.extract_policy(pdf_path)

    assert result["facts"]["insurer"] == "Example Test Insurance Ltd"
    assert len(messages) == 2
    assert "failed schema validation" in messages[1][1]["content"][-1]["text"]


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
    if not (
        os.getenv("EXTRACTOR_LLM_API_KEY")
        or os.getenv("LLM_API_KEY")
    ):
        pytest.skip("Set LLM_API_KEY to run real-provider extraction tests.")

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
        if field == "premium":
            for premium_field, premium_value in value.items():
                if premium_value is not None:
                    assert f"premium.{premium_field}" in result["evidence"]
        elif value is not None:
            assert field in result["evidence"]

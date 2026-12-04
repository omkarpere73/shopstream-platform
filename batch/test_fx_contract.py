"""Tests for contracts/fx_rates.yaml (ticket #67).

The contract is checked against the real code, so a rename in fx_rates.py fails here
instead of silently breaking Finance.
"""

import json
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml
from fx_rates import API_URL, DEFAULT_BASE, DEFAULT_QUOTES, FxRate, rates_to_lines

CONTRACT_PATH = Path(__file__).resolve().parent.parent / "contracts" / "fx_rates.yaml"
REQUIRED_KEYS = ("source", "owner", "schema_version", "fields", "slas")
ALLOWED_TYPES = {"string", "date", "decimal"}


def load_contract(path: Path = CONTRACT_PATH) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"{path} must hold a YAML mapping")
    return data


def missing_keys(contract: Mapping[str, Any]) -> list[str]:
    return [key for key in REQUIRED_KEYS if key not in contract]


def test_contract_has_all_required_keys() -> None:
    assert missing_keys(load_contract()) == []


def test_missing_keys_reports_a_removed_key() -> None:
    contract = load_contract()
    del contract["slas"]
    assert missing_keys(contract) == ["slas"]


def test_fields_match_what_the_pipeline_writes() -> None:
    sample = FxRate(date(2026, 12, 2), DEFAULT_BASE, DEFAULT_QUOTES[0], Decimal("1.5"))
    written = set(json.loads(rates_to_lines([sample])[0]))
    declared = {field["name"] for field in load_contract()["fields"]}
    assert declared == written


def test_every_field_declares_type_and_required() -> None:
    for field in load_contract()["fields"]:
        assert field["type"] in ALLOWED_TYPES
        assert isinstance(field["required"], bool)


def test_expectations_match_the_code() -> None:
    expectations = load_contract()["expectations"]
    assert expectations["api_url"] == API_URL
    assert expectations["base"] == DEFAULT_BASE
    assert expectations["quotes"] == list(DEFAULT_QUOTES)

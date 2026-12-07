"""Tests for contracts/clickstream_events.yaml (ticket #75).

The contract is compared with the real validator and the real simulator, so a change in
either one fails here instead of silently drifting.
"""

import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml
from event_validation import ALLOWED_EVENT_TYPES, REQUIRED_FIELDS

ROOT = Path(__file__).resolve().parent.parent
CONTRACT_PATH = ROOT / "contracts" / "clickstream_events.yaml"
SIMULATOR_DIR = ROOT / "simulator"
REQUIRED_KEYS = ("source", "owner", "schema_version", "fields", "slas")
ALLOWED_TYPES = {"string", "timestamp", "decimal", "int"}


def load_contract(path: Path = CONTRACT_PATH) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"{path} must hold a YAML mapping")
    return data


def missing_keys(contract: Mapping[str, Any]) -> list[str]:
    return [key for key in REQUIRED_KEYS if key not in contract]


def simulator_facts() -> tuple[int, float]:
    """The simulator's schema version and anonymous-user rate."""
    if str(SIMULATOR_DIR) not in sys.path:
        sys.path.insert(0, str(SIMULATOR_DIR))
    from event_generator import ANONYMOUS_RATE, SCHEMA_VERSION

    return SCHEMA_VERSION, ANONYMOUS_RATE


def test_contract_has_all_required_keys() -> None:
    assert missing_keys(load_contract()) == []


def test_missing_keys_reports_a_removed_key() -> None:
    contract = load_contract()
    del contract["slas"]
    assert missing_keys(contract) == ["slas"]


def test_field_names_match_the_validator() -> None:
    declared = {field["name"] for field in load_contract()["fields"]}
    assert declared == set(REQUIRED_FIELDS)


def test_event_types_match_the_validator() -> None:
    declared = set(load_contract()["expectations"]["event_types"])
    assert declared == set(ALLOWED_EVENT_TYPES)


def test_schema_version_matches_the_simulator() -> None:
    version, _ = simulator_facts()
    assert load_contract()["schema_version"] == version


def test_every_field_declares_type_and_required() -> None:
    for field in load_contract()["fields"]:
        assert field["type"] in ALLOWED_TYPES
        assert isinstance(field["required"], bool)


def test_only_user_id_is_nullable_and_its_limit_covers_the_simulator() -> None:
    contract = load_contract()
    nullable = [field["name"] for field in contract["fields"] if field.get("nullable")]
    assert nullable == ["user_id"]
    _, anonymous_rate = simulator_facts()
    assert contract["slas"]["max_null_rate"]["user_id"] >= anonymous_rate

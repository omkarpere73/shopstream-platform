"""Tests for streaming/event_validation.py (ticket #73).

The first tests use real sends from the simulator, so the validator is checked against
the simulator's own ground-truth labels, not against my memory of the rules.
"""

import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from event_validation import (
    ALLOWED_EVENT_TYPES,
    DeadLetter,
    ValidEvent,
    dead_letter_row,
    validate_message,
)

SIMULATOR_DIR = Path(__file__).resolve().parent.parent / "simulator"
NOW = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)


def sample_event() -> dict[str, object]:
    return {
        "event_id": "0b6f3d1e-5a0c-4c55-9d2a-3f1f6a7c9e10",
        "event_type": "purchase",
        "event_time": "2026-12-05T09:59:30.000Z",
        "user_id": "u_00042",
        "session_id": "s_00007",
        "product_id": "p_0123",
        "price": "1299.00",
        "device": "mobile",
        "country": "IN",
        "schema_version": 2,
    }


def simulator_sends() -> list[tuple[str, str]]:
    """Real sends (kind, text) from the simulator: seed 7, 1000 events."""
    if str(SIMULATOR_DIR) not in sys.path:
        sys.path.insert(0, str(SIMULATOR_DIR))
    from event_generator import generate_events
    from send_plan import build_send_plan

    start = datetime(2026, 10, 27, 10, 0, tzinfo=UTC)
    events = generate_events(seed=7, count=1000, start=start, step=timedelta(seconds=1))
    return [(send.kind, send.text) for send in build_send_plan(events, seed=7)]


def reason_of(item: ValidEvent | DeadLetter) -> str:
    assert isinstance(item, DeadLetter)
    return item.error_reason


def test_every_simulator_send_matches_its_ground_truth_kind() -> None:
    sends = simulator_sends()
    malformed = 0
    for kind, text in sends:
        result = validate_message(text, NOW)
        if kind == "malformed":
            malformed += 1
            assert isinstance(result, DeadLetter), text
        else:
            assert isinstance(result, ValidEvent), (kind, text)
    assert malformed >= 1


def test_allowed_event_types_match_the_simulator() -> None:
    simulator_sends()
    from event_generator import EVENT_TYPES

    assert ALLOWED_EVENT_TYPES == {name for name, _ in EVENT_TYPES}


def test_valid_event_is_typed() -> None:
    result = validate_message(json.dumps(sample_event()), NOW)
    assert isinstance(result, ValidEvent)
    assert str(result.price) == "1299.00"
    assert result.event_time.tzinfo is not None
    assert result.schema_version == 2


def test_broken_json_keeps_the_exact_text() -> None:
    raw = '{"event_id": "abc"'
    result = validate_message(raw, NOW)
    assert isinstance(result, DeadLetter)
    assert result.raw_payload == raw
    assert result.error_reason.startswith("not valid JSON")


def test_raw_payload_is_not_stripped_or_cleaned() -> None:
    raw = "  {bad json \n"
    result = validate_message(raw, NOW)
    assert isinstance(result, DeadLetter)
    assert result.raw_payload == raw


def test_json_that_is_not_an_object_is_rejected() -> None:
    assert reason_of(validate_message("[1, 2]", NOW)) == "expected a JSON object"


def test_missing_fields_are_reported_together() -> None:
    event = sample_event()
    del event["event_id"]
    del event["price"]
    reason = reason_of(validate_message(json.dumps(event), NOW))
    assert reason == "missing fields: event_id, price"


def test_all_problems_in_one_message_are_reported_together() -> None:
    event = sample_event()
    event["event_type"] = "refund"
    event["schema_version"] = "two"
    event["price"] = "-5"
    reason = reason_of(validate_message(json.dumps(event), NOW))
    assert "event_type 'refund' is not allowed" in reason
    assert "schema_version is not an integer" in reason
    assert "price is not a positive number" in reason


def test_nan_and_negative_prices_are_rejected() -> None:
    for bad in ("NaN", "Infinity", "-1", "0", "abc"):
        event = sample_event()
        event["price"] = bad
        result = validate_message(json.dumps(event), NOW)
        assert isinstance(result, DeadLetter), bad


def test_anonymous_user_is_allowed() -> None:
    event = sample_event()
    event["user_id"] = None
    result = validate_message(json.dumps(event), NOW)
    assert isinstance(result, ValidEvent)
    assert result.user_id is None


def test_missing_user_id_key_is_rejected() -> None:
    event = sample_event()
    del event["user_id"]
    assert reason_of(validate_message(json.dumps(event), NOW)) == "missing fields: user_id"


def test_unknown_extra_field_is_tolerated() -> None:
    event = sample_event()
    event["coupon_code"] = "WELCOME10"
    assert isinstance(validate_message(json.dumps(event), NOW), ValidEvent)


def test_naive_ingestion_time_is_refused() -> None:
    with pytest.raises(ValueError):
        validate_message("{}", datetime(2026, 12, 5, 10, 0))


def test_dead_letter_row_has_exactly_the_adr_008_columns() -> None:
    result = validate_message("not json", NOW)
    assert isinstance(result, DeadLetter)
    row = dead_letter_row(result)
    assert set(row) == {"raw_payload", "error_reason", "ingestion_time"}
    assert row["raw_payload"] == "not json"
    assert row["ingestion_time"] == "2026-12-05T10:00:00.000Z"

"""Tests for batch/fx_rates.py (issue #65)."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from fx_rates import (
    FxValidationError,
    build_url,
    parse_payload,
    partition_dir,
    rates_to_lines,
    validate_rates,
)

DAY = date(2026, 12, 2)
# A real answer from the API on 3 Dec 2026.
REAL = (
    '[{"date":"2026-12-02","base":"USD","quote":"EUR","rate":0.91865},'
    '{"date":"2026-12-02","base":"USD","quote":"GBP","rate":0.76672},'
    '{"date":"2026-12-02","base":"USD","quote":"INR","rate":92.6}]'
)


def _row(
    quote: str, rate: object = Decimal("1.5"), day: str = "2026-12-02", base: str = "USD"
) -> dict[str, object]:
    return {"date": day, "base": base, "quote": quote, "rate": rate}


def _good() -> list[object]:
    return [_row("EUR"), _row("GBP"), _row("INR")]


def test_build_url() -> None:
    assert build_url(DAY) == (
        "https://api.frankfurter.dev/v2/rates?date=2026-12-02&base=USD&quotes=EUR,GBP,INR"
    )


def test_parse_real_payload_keeps_decimals() -> None:
    rows = parse_payload(REAL.replace("92.6}", "92.60}"))
    assert len(rows) == 3
    assert isinstance(rows[2], dict)
    assert str(rows[2]["rate"]) == "92.60"


def test_parse_rejects_bad_json() -> None:
    with pytest.raises(FxValidationError, match="not valid JSON"):
        parse_payload("{broken")


def test_parse_rejects_non_list() -> None:
    with pytest.raises(FxValidationError, match="list"):
        parse_payload('{"rate": 1}')


def test_valid_rates_sorted_by_quote() -> None:
    rates = validate_rates(parse_payload(REAL), DAY)
    assert [rate.quote for rate in rates] == ["EUR", "GBP", "INR"]
    assert rates[2].rate == Decimal("92.6")
    assert rates[2].rate_date == DAY


def test_wrong_date_rejected() -> None:
    rows = [_row("EUR"), _row("GBP"), _row("INR", day="2026-12-01")]
    with pytest.raises(FxValidationError, match="not the requested"):
        validate_rates(rows, DAY)


def test_wrong_base_rejected() -> None:
    rows = [_row("EUR"), _row("GBP"), _row("INR", base="EUR")]
    with pytest.raises(FxValidationError, match="base"):
        validate_rates(rows, DAY)


def test_unexpected_quote_rejected() -> None:
    with pytest.raises(FxValidationError, match="unexpected quote"):
        validate_rates([*_good(), _row("JPY")], DAY)


def test_missing_quote_rejected() -> None:
    with pytest.raises(FxValidationError, match="missing quotes: INR"):
        validate_rates([_row("EUR"), _row("GBP")], DAY)


def test_empty_list_rejected() -> None:
    with pytest.raises(FxValidationError, match="missing quotes"):
        validate_rates([], DAY)


def test_duplicate_quote_rejected() -> None:
    with pytest.raises(FxValidationError, match="duplicate quote"):
        validate_rates([*_good(), _row("INR")], DAY)


@pytest.mark.parametrize("bad", [0, -1, "92.6", None, True])
def test_bad_rate_rejected(bad: object) -> None:
    rows = [_row("EUR"), _row("GBP"), _row("INR", rate=bad)]
    with pytest.raises(FxValidationError, match="positive number"):
        validate_rates(rows, DAY)


def test_non_object_row_rejected() -> None:
    with pytest.raises(FxValidationError, match="not an object"):
        validate_rates([*_good(), "oops"], DAY)


def test_all_problems_are_reported_together() -> None:
    rows = [_row("EUR", base="EUR"), _row("GBP"), _row("INR", day="2026-12-01")]
    with pytest.raises(FxValidationError) as info:
        validate_rates(rows, DAY)
    message = str(info.value)
    assert "base" in message
    assert "not the requested" in message


def test_lines_are_stable_and_use_text_rates() -> None:
    rates = validate_rates(parse_payload(REAL), DAY)
    lines = rates_to_lines(rates)
    expected = '{"base": "USD", "quote": "EUR", ' '"rate": "0.91865", "rate_date": "2026-12-02"}'
    assert lines[0] == expected
    assert json.loads(lines[2])["rate"] == "92.6"
    assert rates_to_lines(list(reversed(rates))) == lines


def test_partition_dir() -> None:
    assert partition_dir(Path("/data/fx"), DAY) == Path("/data/fx/rate_date=2026-12-02")

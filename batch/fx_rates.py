"""Pure functions for the FX rates pipeline (guide 8.3, ticket #65).

No network, no files, no real clock. The DAG calls these; a small I/O layer fetches and
writes. Rates are parsed as Decimal, never float, so money values do not pick up
rounding noise.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlencode

API_URL = "https://api.frankfurter.dev/v2/rates"
DEFAULT_BASE = "USD"
DEFAULT_QUOTES: tuple[str, ...] = ("EUR", "GBP", "INR")


class FxValidationError(ValueError):
    """The API answer is not what the data contract promises."""


@dataclass(frozen=True)
class FxRate:
    rate_date: date
    base: str
    quote: str
    rate: Decimal


def build_url(day: date, base: str = DEFAULT_BASE, quotes: Sequence[str] = DEFAULT_QUOTES) -> str:
    """The request URL for one day, for example ...?date=2026-12-02&base=USD&quotes=EUR,GBP,INR."""
    query = urlencode({"date": day.isoformat(), "base": base, "quotes": ",".join(quotes)}, safe=",")
    return f"{API_URL}?{query}"


def parse_payload(text: str) -> list[object]:
    """Turn the API text into a list. Numbers become Decimal, so 92.60 stays 92.60."""
    try:
        data = json.loads(text, parse_float=Decimal)
    except json.JSONDecodeError as error:
        raise FxValidationError(f"not valid JSON: {error}") from error
    if not isinstance(data, list):
        raise FxValidationError("expected a JSON list of rates")
    return data


def _check_row(
    index: int,
    row: dict[object, object],
    requested: date,
    base: str,
    quotes: Sequence[str],
    problems: list[str],
) -> FxRate | None:
    """Check one row. Add every problem found to `problems`; return the rate if all is well."""
    before = len(problems)
    label = f"row {index}"
    if row.get("date") != requested.isoformat():
        problems.append(f"{label}: date {row.get('date')!r} is not the requested {requested}")
    if row.get("base") != base:
        problems.append(f"{label}: base {row.get('base')!r} is not {base}")
    quote = row.get("quote")
    if quote not in quotes:
        problems.append(f"{label}: unexpected quote {quote!r}")
    value = row.get("rate")
    if isinstance(value, bool) or not isinstance(value, int | Decimal) or value <= 0:
        problems.append(f"{label}: rate {value!r} is not a positive number")
    if len(problems) > before:
        return None
    return FxRate(requested, base, str(quote), Decimal(str(value)))


def validate_rates(
    rows: Sequence[object],
    requested: date,
    base: str = DEFAULT_BASE,
    quotes: Sequence[str] = DEFAULT_QUOTES,
) -> list[FxRate]:
    """Return the rates sorted by quote, or raise FxValidationError listing every problem."""
    problems: list[str] = []
    found: dict[str, FxRate] = {}
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            problems.append(f"row {index}: not an object")
            continue
        rate = _check_row(index, row, requested, base, quotes, problems)
        if rate is None:
            continue
        if rate.quote in found:
            problems.append(f"row {index}: duplicate quote {rate.quote}")
            continue
        found[rate.quote] = rate
    missing = sorted(set(quotes) - set(found))
    if missing:
        problems.append(f"missing quotes: {', '.join(missing)}")
    if problems:
        raise FxValidationError("; ".join(problems))
    return [found[quote] for quote in sorted(found)]


def rates_to_lines(rates: Sequence[FxRate]) -> list[str]:
    """One JSON line per rate, sorted by quote. The rate is text, so no float rounding."""
    return [
        json.dumps(
            {
                "rate_date": rate.rate_date.isoformat(),
                "base": rate.base,
                "quote": rate.quote,
                "rate": str(rate.rate),
            },
            sort_keys=True,
        )
        for rate in sorted(rates, key=lambda item: item.quote)
    ]


def partition_dir(root: Path, day: date) -> Path:
    """Folder for one date. A rerun for the same date writes to the same folder only."""
    return root / f"rate_date={day.isoformat()}"

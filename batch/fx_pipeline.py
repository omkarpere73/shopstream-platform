"""Fetch, validate and write the FX rates for one date (guide 8.3, ticket #65).

The only file that touches the network and the disk for this pipeline. The fetch function
is passed in, so tests never need the internet. A run for one date writes only inside that
date's folder, so a rerun can never duplicate rows or touch another date.
"""

import os
import tempfile
import urllib.request
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path

from fx_rates import build_url, parse_payload, partition_dir, rates_to_lines, validate_rates

RAW_FILE = "raw.json"
VALIDATED_FILE = "rates.jsonl"
DEFAULT_TIMEOUT_SECONDS = 30

Fetcher = Callable[[str], str]


def fetch_text(url: str, timeout: int = DEFAULT_TIMEOUT_SECONDS) -> str:
    """GET the URL and return the body. A non-2xx answer raises, so the DAG can retry."""
    if not url.startswith("https://"):
        raise ValueError(f"only https URLs are allowed: {url}")
    with urllib.request.urlopen(url, timeout=timeout) as response:
        return response.read().decode("utf-8")


def as_file_text(lines: Sequence[str]) -> str:
    """Join lines into file text with one newline after every line."""
    return "".join(f"{line}\n" for line in lines)


def write_text_atomic(path: Path, text: str) -> None:
    """Write to a temp file in the same folder, then swap it in. No half-written files."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle_id, temp_name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(handle_id, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(temp_name, path)
    except BaseException:
        Path(temp_name).unlink(missing_ok=True)
        raise


def run_fx_day(day: date, root: Path, fetch: Fetcher = fetch_text) -> Path:
    """Fetch one day, validate it, then write raw.json and rates.jsonl. Return rates.jsonl.

    Validation happens before any write: a bad answer raises FxValidationError and leaves
    the folder exactly as it was. The validated file is written last.
    """
    raw = fetch(build_url(day))
    rates = validate_rates(parse_payload(raw), day)
    folder = partition_dir(root, day)
    write_text_atomic(folder / RAW_FILE, raw)
    write_text_atomic(folder / VALIDATED_FILE, as_file_text(rates_to_lines(rates)))
    return folder / VALIDATED_FILE

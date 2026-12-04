"""Tests for batch/fx_pipeline.py (issue #65). No network: the fetch function is fake."""

from datetime import date
from pathlib import Path

import pytest
from fx_pipeline import RAW_FILE, VALIDATED_FILE, fetch_text, run_fx_day
from fx_rates import FxValidationError, build_url

DAY = date(2026, 12, 2)
GOOD = (
    '[{"date":"2026-12-02","base":"USD","quote":"EUR","rate":0.91865},'
    '{"date":"2026-12-02","base":"USD","quote":"GBP","rate":0.76672},'
    '{"date":"2026-12-02","base":"USD","quote":"INR","rate":92.6}]'
)
WRONG_DATE = GOOD.replace("2026-12-02", "2026-12-01")


def _fake(text: str):  # noqa: ANN202
    return lambda url: text


def test_writes_raw_and_validated_files_in_the_date_folder(tmp_path: Path) -> None:
    result = run_fx_day(DAY, tmp_path, _fake(GOOD))
    folder = tmp_path / "rate_date=2026-12-02"
    assert result == folder / VALIDATED_FILE
    assert (folder / RAW_FILE).read_text(encoding="utf-8") == GOOD
    assert len(result.read_text(encoding="utf-8").splitlines()) == 3


def test_rerun_gives_identical_bytes_and_no_extra_files(tmp_path: Path) -> None:
    first = run_fx_day(DAY, tmp_path, _fake(GOOD)).read_bytes()
    second = run_fx_day(DAY, tmp_path, _fake(GOOD)).read_bytes()
    assert first == second
    names = sorted(path.name for path in (tmp_path / "rate_date=2026-12-02").iterdir())
    assert names == sorted([RAW_FILE, VALIDATED_FILE])


def test_rerun_does_not_touch_other_dates(tmp_path: Path) -> None:
    other = tmp_path / "rate_date=2026-12-01"
    other.mkdir()
    (other / VALIDATED_FILE).write_text("keep\n", encoding="utf-8")
    run_fx_day(DAY, tmp_path, _fake(GOOD))
    assert (other / VALIDATED_FILE).read_text(encoding="utf-8") == "keep\n"


def test_bad_payload_raises_and_writes_nothing(tmp_path: Path) -> None:
    with pytest.raises(FxValidationError):
        run_fx_day(DAY, tmp_path, _fake(WRONG_DATE))
    assert list(tmp_path.iterdir()) == []


def test_failed_rerun_keeps_the_previous_good_files(tmp_path: Path) -> None:
    result = run_fx_day(DAY, tmp_path, _fake(GOOD))
    before = result.read_bytes()
    with pytest.raises(FxValidationError):
        run_fx_day(DAY, tmp_path, _fake(WRONG_DATE))
    assert result.read_bytes() == before
    assert (result.parent / RAW_FILE).read_text(encoding="utf-8") == GOOD


def test_fetch_receives_the_built_url(tmp_path: Path) -> None:
    seen: list[str] = []

    def fetch(url: str) -> str:
        seen.append(url)
        return GOOD

    run_fx_day(DAY, tmp_path, fetch)
    assert seen == [build_url(DAY)]


def test_fetch_text_rejects_non_https() -> None:
    with pytest.raises(ValueError, match="https"):
        fetch_text("http://example.com")

from datetime import UTC, datetime
from pathlib import Path

from malformed_burst import build_burst, main
from send_plan import is_valid_event_text

START = datetime(2026, 10, 27, 11, tzinfo=UTC)


def test_burst_has_the_exact_count_and_nothing_valid() -> None:
    plan = build_burst(99, 1000, START)
    assert len(plan) == 1000
    assert len({send.text for send in plan}) == 1000
    assert not any(is_valid_event_text(send.text) for send in plan)


def test_same_seed_gives_the_same_burst() -> None:
    assert build_burst(99, 50, START) == build_burst(99, 50, START)


def test_main_writes_sends_and_ground_truth(tmp_path: Path) -> None:
    assert main(["--seed", "99", "--count", "5", "--out-dir", str(tmp_path)]) == 0
    assert len((tmp_path / "sends.jsonl").read_text().splitlines()) == 5
    assert len((tmp_path / "ground_truth.jsonl").read_text().splitlines()) == 5

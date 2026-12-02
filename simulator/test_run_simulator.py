"""Tests for the simulator runner. Run: .venv/bin/pytest simulator -q"""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from run_simulator import GROUND_TRUTH_FILE, SENDS_FILE, main, send_line
from send_plan import PlannedSend

BASE_ARGS = ["--seed", "7", "--count", "1000"]


def run(out_dir: Path, *extra: str) -> int:
    return main([*BASE_ARGS, "--out-dir", str(out_dir), *extra])


def read_lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


def test_runner_writes_two_files_with_matching_lines(tmp_path: Path) -> None:
    assert run(tmp_path) == 0
    sends = read_lines(tmp_path / SENDS_FILE)
    truth = read_lines(tmp_path / GROUND_TRUTH_FILE)
    assert len(sends) == len(truth) >= 1000
    pairs = zip(sends, truth, strict=True)
    for number, (send_text, truth_text) in enumerate(pairs, start=1):
        assert json.loads(send_text)["seq"] == number
        assert json.loads(truth_text)["seq"] == number


def test_same_arguments_give_identical_files(tmp_path: Path) -> None:
    first, second = tmp_path / "first", tmp_path / "second"
    assert run(first) == 0
    assert run(second) == 0
    for name in (SENDS_FILE, GROUND_TRUTH_FILE):
        assert (first / name).read_bytes() == (second / name).read_bytes()


def test_different_seed_gives_different_files(tmp_path: Path) -> None:
    assert run(tmp_path / "a") == 0
    other = ["--seed", "8", "--count", "1000", "--out-dir", str(tmp_path / "b")]
    assert main(other) == 0
    first = (tmp_path / "a" / SENDS_FILE).read_bytes()
    assert first != (tmp_path / "b" / SENDS_FILE).read_bytes()


def test_existing_files_are_not_overwritten_without_force(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(tmp_path) == 0
    original = (tmp_path / SENDS_FILE).read_bytes()
    (tmp_path / SENDS_FILE).write_text("keep me\n", encoding="utf-8")
    assert run(tmp_path) == 1
    assert (tmp_path / SENDS_FILE).read_text(encoding="utf-8") == "keep me\n"
    assert "--force" in capsys.readouterr().err
    assert run(tmp_path, "--force") == 0
    assert (tmp_path / SENDS_FILE).read_bytes() == original


def test_rate_flags_reach_the_plan(tmp_path: Path) -> None:
    zero = [
        "--malformed-rate", "0",
        "--late-rate", "0",
        "--very-late-rate", "0",
        "--duplicate-rate", "0",
    ]  # fmt: skip
    assert run(tmp_path, *zero) == 0
    truth = [json.loads(line) for line in read_lines(tmp_path / GROUND_TRUTH_FILE)]
    assert len(truth) == 1000
    assert {line["kind"] for line in truth} == {"valid"}


def test_bad_rates_exit_with_code_two_and_write_nothing(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as raised:
        run(tmp_path, "--late-rate", "0.9", "--duplicate-rate", "0.9")
    assert raised.value.code == 2
    assert not (tmp_path / SENDS_FILE).exists()


@pytest.mark.parametrize(
    "bad_flags",
    [["--start", "2026-10-27T10:00:00"], ["--step-ms", "0"], ["--count", "0"]],
)
def test_bad_arguments_exit_with_code_two(tmp_path: Path, bad_flags: list[str]) -> None:
    with pytest.raises(SystemExit) as raised:
        run(tmp_path, *bad_flags)
    assert raised.value.code == 2


def test_send_line_keeps_the_payload_text_and_hides_the_fate() -> None:
    broken = '{"event_id": "abc", "event_type": '
    moment = datetime(2026, 10, 27, 10, 0, tzinfo=UTC)
    send = PlannedSend(seq=3, kind="malformed", send_time=moment, text=broken)
    data = json.loads(send_line(send))
    assert data == {"seq": 3, "send_time": "2026-10-27T10:00:00.000Z", "text": broken}


def test_summary_line_is_printed(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(tmp_path) == 0
    out = capsys.readouterr().out
    assert out.startswith("wrote ")
    assert "valid=" in out

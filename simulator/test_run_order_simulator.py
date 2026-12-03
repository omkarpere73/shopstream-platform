"""Tests for simulator/run_order_simulator.py (issue #63)."""

import json
from pathlib import Path

import pytest
from run_order_simulator import CHANGES_FILE, main

KEYS = {"change_id", "change_time", "table", "op", "key", "row"}


def _args(out_dir: Path, *extra: str) -> list[str]:
    return ["--seed", "7", "--count", "200", "--out-dir", str(out_dir), *extra]


def test_writes_one_valid_json_line_per_change(tmp_path: Path) -> None:
    assert main(_args(tmp_path)) == 0
    lines = (tmp_path / CHANGES_FILE).read_text(encoding="utf-8").splitlines()
    assert len(lines) == 200
    first = json.loads(lines[0])
    assert set(first) == KEYS
    assert first["change_id"] == 1


def test_file_ends_with_a_newline(tmp_path: Path) -> None:
    main(_args(tmp_path))
    assert (tmp_path / CHANGES_FILE).read_text(encoding="utf-8").endswith("\n")


def test_same_arguments_give_identical_bytes(tmp_path: Path) -> None:
    first, second = tmp_path / "a", tmp_path / "b"
    main(_args(first))
    main(_args(second))
    assert (first / CHANGES_FILE).read_bytes() == (second / CHANGES_FILE).read_bytes()


def test_refuses_to_overwrite_without_force(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(_args(tmp_path))
    path = tmp_path / CHANGES_FILE
    path.write_text("keep\n", encoding="utf-8")
    assert main(_args(tmp_path)) == 1
    assert path.read_text(encoding="utf-8") == "keep\n"
    assert "--force" in capsys.readouterr().err


def test_force_overwrites(tmp_path: Path) -> None:
    main(_args(tmp_path))
    path = tmp_path / CHANGES_FILE
    path.write_text("keep\n", encoding="utf-8")
    assert main(_args(tmp_path, "--force")) == 0
    assert len(path.read_text(encoding="utf-8").splitlines()) == 200


def test_bad_count_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as info:
        main(["--seed", "7", "--count", "0", "--out-dir", str(tmp_path)])
    assert info.value.code == 2


def test_summary_line_names_the_count(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    main(_args(tmp_path))
    assert capsys.readouterr().out.startswith("wrote 200 changes to ")

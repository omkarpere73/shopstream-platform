import json
from pathlib import Path

import pytest
from publish_sends import build_parser, load_sends, parse_send_line, receipt_line
from run_simulator import main as simulate


def test_send_line_keeps_broken_json_text_exactly() -> None:
    broken = '{"event_id": "abc", "price": '
    line = json.dumps({"seq": 7, "send_time": "2026-10-27T10:00:00Z", "text": broken})
    send = parse_send_line(line)
    assert send.seq == 7
    assert send.text == broken


def test_line_without_text_is_rejected() -> None:
    with pytest.raises(ValueError, match="not a send line"):
        parse_send_line(json.dumps({"seq": 1}))


def test_repeated_seq_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "sends.jsonl"
    line = json.dumps({"seq": 1, "text": "x"})
    path.write_text(f"{line}\n{line}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="repeated seq"):
        load_sends(path)


def test_seed_7_plan_loads_1019_sends_in_seq_order(tmp_path: Path) -> None:
    assert simulate(["--seed", "7", "--count", "1000", "--out-dir", str(tmp_path)]) == 0
    sends = load_sends(tmp_path / "sends.jsonl")
    assert len(sends) == 1019
    assert [send.seq for send in sends] == list(range(1, 1020))


def test_receipt_line_is_json_with_seq_and_message_id() -> None:
    assert json.loads(receipt_line(3, "123")) == {"seq": 3, "message_id": "123"}


def test_parser_requires_project_topic_sends_and_receipt() -> None:
    with pytest.raises(SystemExit):
        build_parser().parse_args(["--project", "p", "--topic", "t"])

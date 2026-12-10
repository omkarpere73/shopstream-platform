"""Publish a simulator send plan to a real Pub/Sub topic (ticket #92).

Example, from the repo root, in the Spark venv (the only venv with google-cloud-pubsub):
.venv-spark/bin/python simulator/publish_sends.py --project shopstream-dev
    --topic clickstream-events --sends /tmp/shopstream_sim/sends.jsonl
    --receipt /tmp/shopstream_sim/published.jsonl

Every line's text goes out byte for byte as UTF-8, in seq order, with seq as a message
attribute. ground_truth.jsonl (run_simulator.py) is the answer key; published.jsonl is the
receipt: one line per message Pub/Sub accepted, with its message_id. No pacing yet: the
whole plan goes out as one burst. A rerun publishes everything again (Pub/Sub has no
publish-side dedupe), so rerun only into a drained subscription. google-cloud-pubsub is
imported inside main, so the pure parts are tested without it.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

PUBLISH_TIMEOUT_SECONDS = 60


@dataclass(frozen=True)
class Send:
    seq: int
    text: str


def parse_send_line(line: str) -> Send:
    """One sends.jsonl line to a Send. The text is kept exactly, broken JSON included."""
    data = json.loads(line)
    seq = data.get("seq") if isinstance(data, dict) else None
    text = data.get("text") if isinstance(data, dict) else None
    if not isinstance(seq, int) or isinstance(seq, bool) or not isinstance(text, str):
        raise ValueError(f"not a send line: {line[:80]!r}")
    return Send(seq=seq, text=text)


def load_sends(path: Path) -> list[Send]:
    """All sends in file order. Refuses a repeated seq, which would break the accounting."""
    lines = path.read_text(encoding="utf-8").splitlines()
    sends = [parse_send_line(line) for line in lines if line.strip()]
    seqs = [send.seq for send in sends]
    if len(set(seqs)) != len(seqs):
        raise ValueError(f"repeated seq in {path}")
    return sends


def receipt_line(seq: int, message_id: str) -> str:
    """One receipt line: which planned send Pub/Sub accepted, and under which id."""
    return json.dumps({"seq": seq, "message_id": message_id})


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Publish a send plan to Pub/Sub.")
    parser.add_argument("--project", required=True, help="GCP project of the topic")
    parser.add_argument("--topic", required=True, help="topic name, not the full path")
    parser.add_argument("--sends", type=Path, required=True, help="sends.jsonl to publish")
    parser.add_argument("--receipt", type=Path, required=True, help="published.jsonl to write")
    parser.add_argument("--force", action="store_true", help="overwrite an existing receipt")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Exit code 0 when every send was accepted, 1 otherwise, 2 for bad arguments."""
    args = build_parser().parse_args(argv)
    if args.receipt.exists() and not args.force:
        print(f"error: {args.receipt} exists; use --force to overwrite", file=sys.stderr)
        return 1
    sends = load_sends(args.sends)

    from google.cloud import pubsub_v1

    client = pubsub_v1.PublisherClient()
    topic_path = client.topic_path(args.project, args.topic)
    futures = [
        (send.seq, client.publish(topic_path, send.text.encode("utf-8"), seq=str(send.seq)))
        for send in sends
    ]
    lines: list[str] = []
    failed = 0
    for seq, future in futures:
        try:
            message_id = future.result(timeout=PUBLISH_TIMEOUT_SECONDS)
        except Exception as error:
            failed += 1
            print(f"error: seq {seq} not published: {error}", file=sys.stderr)
            continue
        lines.append(receipt_line(seq, message_id))
    args.receipt.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(f"{line}\n" for line in lines)
    args.receipt.write_text(text, encoding="utf-8", newline="\n")
    print(f"published {len(lines)} of {len(sends)} sends to {topic_path}; receipt {args.receipt}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

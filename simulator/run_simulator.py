"""Write a send plan and its ground-truth log to files (guide 8.1, ticket #57).

    python simulator/run_simulator.py --seed 7 --count 1000 --out-dir /tmp/shopstream_sim

No network and no real clock. The plan comes from a seed and a fixed start time, so the
same arguments always give byte-identical files. sends.jsonl is what a sender would get
(no fate), ground_truth.jsonl is the answer key. Pacing and real sending come later.
"""

import argparse
import json
import sys
from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta
from pathlib import Path

from event_generator import format_event_time, generate_events
from send_plan import (
    DEFAULT_RATES,
    FateRates,
    PlannedSend,
    build_send_plan,
    ground_truth_lines,
)

SENDS_FILE = "sends.jsonl"
GROUND_TRUTH_FILE = "ground_truth.jsonl"
DEFAULT_START = "2026-10-27T10:00:00Z"
DEFAULT_STEP_MS = 100


def positive_int(text: str) -> int:
    """Argument type: a whole number of at least 1."""
    try:
        value = int(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"not a whole number: {text}") from error
    if value < 1:
        raise argparse.ArgumentTypeError(f"must be at least 1: {text}")
    return value


def parse_start(text: str) -> datetime:
    """Argument type: an ISO time that includes a timezone, for example ...T10:00:00Z."""
    try:
        start = datetime.fromisoformat(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"not an ISO time: {text}") from error
    if start.tzinfo is None:
        raise argparse.ArgumentTypeError(f"start needs a timezone, like Z: {text}")
    return start


def build_parser() -> argparse.ArgumentParser:
    """All command-line flags. The rate defaults come from the send plan, not from here."""
    parser = argparse.ArgumentParser(description="Write a send plan and ground-truth log.")
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--count", type=positive_int, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--start", type=parse_start, default=DEFAULT_START)
    parser.add_argument("--step-ms", type=positive_int, default=DEFAULT_STEP_MS)
    parser.add_argument("--malformed-rate", type=float, default=DEFAULT_RATES.malformed)
    parser.add_argument("--late-rate", type=float, default=DEFAULT_RATES.late)
    parser.add_argument("--very-late-rate", type=float, default=DEFAULT_RATES.very_late)
    parser.add_argument("--duplicate-rate", type=float, default=DEFAULT_RATES.duplicate)
    parser.add_argument("--force", action="store_true", help="overwrite existing files")
    return parser


def make_plan(
    seed: int, count: int, start: datetime, step: timedelta, rates: FateRates
) -> list[PlannedSend]:
    """Events from the seed, then the send plan from the same seed."""
    return build_send_plan(generate_events(seed, count, start, step), seed, rates)


def send_line(send: PlannedSend) -> str:
    """One JSON line per send. The payload stays a string, so broken JSON survives.

    The fate (kind) is left out on purpose: a sender must not know it.
    """
    return json.dumps(
        {
            "seq": send.seq,
            "send_time": format_event_time(send.send_time),
            "text": send.text,
        }
    )


def as_file_text(lines: Iterable[str]) -> str:
    """Join lines into file text with one newline after every line."""
    return "".join(f"{line}\n" for line in lines)


def write_outputs(out_dir: Path, plan: Sequence[PlannedSend], force: bool) -> tuple[Path, Path]:
    """Write both files. Refuse to overwrite unless force is set."""
    sends_path = out_dir / SENDS_FILE
    truth_path = out_dir / GROUND_TRUTH_FILE
    existing = [path.name for path in (sends_path, truth_path) if path.exists()]
    if existing and not force:
        names = ", ".join(existing)
        raise FileExistsError(f"{names} already in {out_dir}; use --force to overwrite")
    out_dir.mkdir(parents=True, exist_ok=True)
    sends_path.write_text(
        as_file_text(send_line(send) for send in plan), encoding="utf-8", newline="\n"
    )
    truth_path.write_text(as_file_text(ground_truth_lines(plan)), encoding="utf-8", newline="\n")
    return sends_path, truth_path


def summary(plan: Sequence[PlannedSend], sends_path: Path, truth_path: Path) -> str:
    """One line for the terminal: how many sends, where, and the count per kind."""
    counts: dict[str, int] = {}
    for send in plan:
        counts[send.kind] = counts.get(send.kind, 0) + 1
    parts = " ".join(f"{kind}={number}" for kind, number in sorted(counts.items()))
    return f"wrote {len(plan)} sends to {sends_path} and {truth_path} ({parts})"


def main(argv: Sequence[str] | None = None) -> int:
    """Exit code 0 on success, 1 if files exist without --force, 2 for bad arguments."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        rates = FateRates(
            malformed=args.malformed_rate,
            late=args.late_rate,
            very_late=args.very_late_rate,
            duplicate=args.duplicate_rate,
        )
    except ValueError as error:
        parser.error(str(error))
    step = timedelta(milliseconds=args.step_ms)
    plan = make_plan(args.seed, args.count, args.start, step, rates)
    try:
        sends_path, truth_path = write_outputs(args.out_dir, plan, args.force)
    except FileExistsError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(summary(plan, sends_path, truth_path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

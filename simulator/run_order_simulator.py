"""Write the OLTP change log to a file (guide 8.2, ticket #63).

    python simulator/run_order_simulator.py --seed 7 --count 500 --out-dir /tmp/shopstream_oltp

No database and no real clock. The changes come from a seed and a fixed start time, so
the same arguments always give a byte-identical changes.jsonl. This file is the answer
key that the CDC check in Week 4 compares Cloud SQL and BigQuery against.
"""

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import timedelta
from pathlib import Path

from order_generator import Change, generate_changes
from run_simulator import as_file_text, parse_start, positive_int

CHANGES_FILE = "changes.jsonl"
DEFAULT_START = "2026-10-27T10:00:00Z"
DEFAULT_STEP_MS = 1000


def build_parser() -> argparse.ArgumentParser:
    """All command-line flags."""
    parser = argparse.ArgumentParser(description="Write the OLTP change log.")
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--count", type=positive_int, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--start", type=parse_start, default=DEFAULT_START)
    parser.add_argument("--step-ms", type=positive_int, default=DEFAULT_STEP_MS)
    parser.add_argument("--force", action="store_true", help="overwrite an existing file")
    return parser


def change_line(change: Change) -> str:
    """One JSON line per change. Sorted keys keep the bytes the same on every run."""
    return json.dumps(change, sort_keys=True)


def write_output(out_dir: Path, changes: Sequence[Change], force: bool) -> Path:
    """Write changes.jsonl. Refuse to overwrite unless force is set."""
    path = out_dir / CHANGES_FILE
    if path.exists() and not force:
        raise FileExistsError(f"{path.name} already in {out_dir}; use --force to overwrite")
    out_dir.mkdir(parents=True, exist_ok=True)
    path.write_text(
        as_file_text(change_line(change) for change in changes), encoding="utf-8", newline="\n"
    )
    return path


def summary(changes: Sequence[Change], path: Path) -> str:
    """One line for the terminal: how many changes, where, and the count per table and op."""
    counts: dict[str, int] = {}
    for change in changes:
        key = f"{change['table']}.{change['op']}"
        counts[key] = counts.get(key, 0) + 1
    parts = " ".join(f"{key}={number}" for key, number in sorted(counts.items()))
    return f"wrote {len(changes)} changes to {path} ({parts})"


def main(argv: Sequence[str] | None = None) -> int:
    """Exit code 0 on success, 1 if the file exists without --force, 2 for bad arguments."""
    args = build_parser().parse_args(argv)
    step = timedelta(milliseconds=args.step_ms)
    changes = generate_changes(args.seed, args.count, args.start, step)
    try:
        path = write_output(args.out_dir, changes, args.force)
    except FileExistsError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(summary(changes, path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

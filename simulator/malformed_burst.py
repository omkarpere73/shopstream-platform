"""Write exactly N malformed events for the dead-letter drill (ticket #100).

The send plan uses rates, so it cannot promise an exact number. Here every event is broken
with send_plan.break_event. The same seed gives byte-identical files.
"""

import argparse
import random
from collections.abc import Sequence
from datetime import datetime, timedelta
from pathlib import Path

from event_generator import generate_events
from run_simulator import parse_start, positive_int, write_outputs
from send_plan import PlannedSend, break_event

DEFAULT_START = "2026-10-27T11:00:00Z"
STEP = timedelta(milliseconds=100)


def build_burst(seed: int, count: int, start: datetime) -> list[PlannedSend]:
    """`count` sends, all of kind malformed, in send order."""
    rng = random.Random(seed)
    events = generate_events(seed, count, start, STEP)
    return [
        PlannedSend(
            seq=number,
            kind="malformed",
            send_time=start + STEP * (number - 1),
            text=break_event(rng, event),
        )
        for number, event in enumerate(events, start=1)
    ]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write a burst of malformed events.")
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--count", type=positive_int, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--start", type=parse_start, default=DEFAULT_START)
    args = parser.parse_args(argv)
    plan = build_burst(args.seed, args.count, args.start)
    write_outputs(args.out_dir, plan, force=False)
    print(f"wrote {len(plan)} malformed sends to {args.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

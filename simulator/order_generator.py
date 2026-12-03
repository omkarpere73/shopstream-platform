"""Pure functions that build ShopStream OLTP changes (design doc 4.6, guide 8.2).

No database, no files, no real clock. The caller passes the seed and the start time,
so the same arguments always give the same list of changes. Each change is one line
of the ground truth that the CDC check in Week 4 compares against.
"""

import random
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal

Row = dict[str, str | int]
Change = dict[str, str | int | Row | None]
# (table, operation, primary key, row after the change; None for a delete)
Outcome = tuple[str, str, int, Row | None]

STATUS_FLOW: tuple[str, ...] = ("placed", "paid", "shipped", "delivered", "refunded")
ADVANCEABLE = frozenset({"placed", "paid", "shipped"})
# (name, weight). The weights are my assumption: most changes are orders moving on.
OPERATIONS: tuple[tuple[str, int], ...] = (
    ("new_customer", 15),
    ("new_order", 30),
    ("change_address", 10),
    ("advance_order", 35),
    ("refund_order", 5),
    ("delete_customer", 5),
)
FIRST_NAMES = ("Aarav", "Isha", "Rohan", "Meera", "Kabir", "Anaya", "Vihaan", "Diya")
LAST_NAMES = ("Patil", "Sharma", "Iyer", "Khan", "Reddy", "Joshi", "Singh", "Nair")
STREETS = ("MG Road", "Station Road", "Park Street", "Lake View Road")
CITIES = (
    ("Pune", "MH"),
    ("Mumbai", "MH"),
    ("Bengaluru", "KA"),
    ("Delhi", "DL"),
    ("Chennai", "TN"),
    ("Hyderabad", "TS"),
)


@dataclass
class SimState:
    """What exists right now. It lets later changes refer to earlier rows."""

    customers: dict[int, Row] = field(default_factory=dict)
    orders: dict[int, Row] = field(default_factory=dict)
    next_customer_id: int = 1
    next_order_id: int = 1


def format_change_time(moment: datetime) -> str:
    """UTC text with milliseconds and a Z, for example 2026-10-27T10:00:00.000Z."""
    if moment.tzinfo is None:
        raise ValueError("moment must be timezone-aware (use UTC)")
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _pick(rng: random.Random, options: tuple[tuple[str, int], ...]) -> str:
    """Pick one name from (name, weight) pairs. More weight means picked more often."""
    names = [name for name, _ in options]
    weights = [weight for _, weight in options]
    return rng.choices(names, weights=weights, k=1)[0]


def _address(rng: random.Random) -> Row:
    city, state = rng.choice(CITIES)
    street = f"{rng.randint(1, 200)} {rng.choice(STREETS)}"
    return {"address": street, "city": city, "state": state}


def _op_new_customer(rng: random.Random, state: SimState, stamp: str) -> Outcome | None:
    customer_id = state.next_customer_id
    state.next_customer_id += 1
    row: Row = {
        "customer_id": customer_id,
        "full_name": f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}",
        "email": f"customer{customer_id}@example.com",
        "phone": f"+91{rng.randint(6_000_000_000, 9_999_999_999)}",
        **_address(rng),
        "created_at": stamp,
        "updated_at": stamp,
    }
    state.customers[customer_id] = row
    return "customers", "insert", customer_id, row


def _op_new_order(rng: random.Random, state: SimState, stamp: str) -> Outcome | None:
    if not state.customers:
        return None
    order_id = state.next_order_id
    state.next_order_id += 1
    total = Decimal(rng.randint(100, 20000)).quantize(Decimal("0.01"))
    row: Row = {
        "order_id": order_id,
        "customer_id": rng.choice(sorted(state.customers)),
        "status": STATUS_FLOW[0],
        "total_amount": str(total),
        "created_at": stamp,
        "updated_at": stamp,
    }
    state.orders[order_id] = row
    return "orders", "insert", order_id, row


def _op_change_address(rng: random.Random, state: SimState, stamp: str) -> Outcome | None:
    if not state.customers:
        return None
    customer_id = rng.choice(sorted(state.customers))
    row = state.customers[customer_id]
    row.update(_address(rng))
    row["updated_at"] = stamp
    return "customers", "update", customer_id, row


def _move_status(
    rng: random.Random, state: SimState, stamp: str, from_states: frozenset[str]
) -> Outcome | None:
    """Move one order from a state in `from_states` to the next state in STATUS_FLOW."""
    order_ids = sorted(i for i, o in state.orders.items() if o["status"] in from_states)
    if not order_ids:
        return None
    order_id = rng.choice(order_ids)
    row = state.orders[order_id]
    row["status"] = STATUS_FLOW[STATUS_FLOW.index(str(row["status"])) + 1]
    row["updated_at"] = stamp
    return "orders", "update", order_id, row


def _op_advance_order(rng: random.Random, state: SimState, stamp: str) -> Outcome | None:
    return _move_status(rng, state, stamp, ADVANCEABLE)


def _op_refund_order(rng: random.Random, state: SimState, stamp: str) -> Outcome | None:
    return _move_status(rng, state, stamp, frozenset({"delivered"}))


def _op_delete_customer(rng: random.Random, state: SimState, stamp: str) -> Outcome | None:
    """Delete a customer who has no orders (a real foreign key would block the rest)."""
    with_orders = {int(o["customer_id"]) for o in state.orders.values()}
    candidates = sorted(c for c in state.customers if c not in with_orders)
    if not candidates:
        return None
    customer_id = rng.choice(candidates)
    del state.customers[customer_id]
    return "customers", "delete", customer_id, None


HANDLERS: dict[str, Callable[[random.Random, SimState, str], Outcome | None]] = {
    "new_customer": _op_new_customer,
    "new_order": _op_new_order,
    "change_address": _op_change_address,
    "advance_order": _op_advance_order,
    "refund_order": _op_refund_order,
    "delete_customer": _op_delete_customer,
}


def generate_changes(seed: int, count: int, start: datetime, step: timedelta) -> list[Change]:
    """Build `count` changes, `step` apart, starting at `start`. Same seed, same changes."""
    rng = random.Random(seed)
    state = SimState()
    changes: list[Change] = []
    for i in range(count):
        stamp = format_change_time(start + step * i)
        outcome = HANDLERS[_pick(rng, OPERATIONS)](rng, state, stamp)
        if outcome is None:  # nothing to act on yet, so add a customer instead
            outcome = _op_new_customer(rng, state, stamp)
        table, operation, key, row = outcome
        changes.append(
            {
                "change_id": i + 1,
                "change_time": stamp,
                "table": table,
                "op": operation,
                "key": key,
                "row": dict(row) if row is not None else None,
            }
        )
    return changes

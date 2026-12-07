"""Pure parse and validate functions for clickstream messages (guide 8.1, ticket #73).

No Spark, no network, no files, no real clock. The streaming job calls validate_message
once per raw message and routes the result: a ValidEvent goes on to Bronze, a DeadLetter
goes to the dead-letter sink (ADR-008). Bad data is never dropped, and the raw text is
never changed, so it can be replayed after a fix.
"""

import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

REQUIRED_FIELDS: tuple[str, ...] = (
    "event_id",
    "event_type",
    "event_time",
    "user_id",
    "session_id",
    "product_id",
    "price",
    "device",
    "country",
    "schema_version",
)
# Same names as the simulator's EVENT_TYPES; a test keeps the two lists equal.
ALLOWED_EVENT_TYPES = frozenset(
    {"page_view", "product_view", "add_to_cart", "checkout_start", "purchase"}
)
TEXT_FIELDS: tuple[str, ...] = ("session_id", "product_id", "device", "country")


@dataclass(frozen=True)
class ValidEvent:
    event_id: str
    event_type: str
    event_time: datetime
    user_id: str | None
    session_id: str
    product_id: str
    price: Decimal
    device: str
    country: str
    schema_version: int


@dataclass(frozen=True)
class DeadLetter:
    """A message that failed parse or validation. raw_payload is the original text."""

    raw_payload: str
    error_reason: str
    ingestion_time: datetime


def _is_text(value: object) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _is_uuid(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        uuid.UUID(value)
    except ValueError:
        return False
    return True


def _is_version(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def _parse_time(value: object) -> datetime | None:
    """An ISO timestamp that carries a timezone, or None."""
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else None


def _parse_price(value: object) -> Decimal | None:
    """A positive, finite number as Decimal (never float), or None."""
    if isinstance(value, bool) or not isinstance(value, str | int | float):
        return None
    try:
        price = Decimal(str(value))
    except InvalidOperation:
        return None
    return price if price.is_finite() and price > 0 else None


def _check(data: dict[str, object]) -> ValidEvent | list[str]:
    """Return the event, or every problem found. Never stops at the first problem."""
    problems: list[str] = []
    missing = [name for name in REQUIRED_FIELDS if name not in data]
    if missing:
        problems.append(f"missing fields: {', '.join(missing)}")
    event_id = data.get("event_id")
    if "event_id" in data and not _is_uuid(event_id):
        problems.append("event_id is not a UUID")
    event_type = data.get("event_type")
    if "event_type" in data and (
        not isinstance(event_type, str) or event_type not in ALLOWED_EVENT_TYPES
    ):
        problems.append(f"event_type {event_type!r} is not allowed")
    event_time = _parse_time(data.get("event_time"))
    if "event_time" in data and event_time is None:
        problems.append("event_time is not an ISO timestamp with a timezone")
    user_id = data.get("user_id")
    if "user_id" in data and user_id is not None and not _is_text(user_id):
        problems.append("user_id is not a string or null")
    for name in TEXT_FIELDS:
        if name in data and not _is_text(data[name]):
            problems.append(f"{name} is not a non-empty string")
    price = _parse_price(data.get("price"))
    if "price" in data and price is None:
        problems.append("price is not a positive number")
    version = data.get("schema_version")
    if "schema_version" in data and not _is_version(version):
        problems.append("schema_version is not an integer of 1 or more")
    if problems or event_time is None or price is None:
        return problems
    return ValidEvent(
        event_id=str(event_id),
        event_type=str(event_type),
        event_time=event_time,
        user_id=None if user_id is None else str(user_id),
        session_id=str(data["session_id"]),
        product_id=str(data["product_id"]),
        price=price,
        device=str(data["device"]),
        country=str(data["country"]),
        schema_version=int(str(version)),
    )


def validate_message(raw: str, ingestion_time: datetime) -> ValidEvent | DeadLetter:
    """Parse and validate one raw message. The clock is passed in, never read here."""
    if ingestion_time.tzinfo is None:
        raise ValueError("ingestion_time must be timezone-aware (use UTC)")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as error:
        return DeadLetter(raw, f"not valid JSON: {error.msg}", ingestion_time)
    if not isinstance(data, dict):
        return DeadLetter(raw, "expected a JSON object", ingestion_time)
    result = _check(data)
    if isinstance(result, list):
        return DeadLetter(raw, "; ".join(result), ingestion_time)
    return result


def dead_letter_row(item: DeadLetter) -> dict[str, str]:
    """The three columns ADR-008 promises: raw_payload, error_reason, ingestion_time."""
    stamp = item.ingestion_time.astimezone(UTC).isoformat(timespec="milliseconds")
    return {
        "raw_payload": item.raw_payload,
        "error_reason": item.error_reason,
        "ingestion_time": stamp.replace("+00:00", "Z"),
    }

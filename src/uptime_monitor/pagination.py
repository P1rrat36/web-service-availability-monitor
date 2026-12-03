import base64
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from uptime_monitor.domain.errors import InvalidValueError

MAX_LIMIT = 200


@dataclass(frozen=True, slots=True)
class Page[T]:
    items: list[T]
    next_cursor: str | None


def validate_limit(limit: int) -> int:
    if not 1 <= limit <= MAX_LIMIT:
        raise InvalidValueError(f"limit must be between 1 and {MAX_LIMIT}")
    return limit


def require_aware(value: datetime | None, name: str) -> None:
    if value is not None and (value.tzinfo is None or value.utcoffset() is None):
        raise InvalidValueError(f"{name} must include a timezone")


def build_page[T](rows: list[T], limit: int, cursor_of: Callable[[T], str]) -> Page[T]:
    """rows must hold up to limit + 1 items: the extra one tells that more data exists."""
    items = rows[:limit]
    has_more = len(rows) > limit
    return Page(items, cursor_of(items[-1]) if has_more else None)


def encode_cursor(*parts: int | str | datetime) -> str:
    payload = [p.isoformat() if isinstance(p, datetime) else p for p in parts]
    raw = json.dumps(payload, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode(cursor: str) -> list[Any]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode()))
    except ValueError as exc:
        raise InvalidValueError("invalid cursor") from exc
    if not isinstance(data, list):
        raise InvalidValueError("invalid cursor")
    return data


def _as_int(value: Any) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise InvalidValueError("invalid cursor")
    return value


def _as_time(value: Any) -> datetime:
    if not isinstance(value, str):
        raise InvalidValueError("invalid cursor")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise InvalidValueError("invalid cursor") from exc
    if parsed.tzinfo is None:
        raise InvalidValueError("invalid cursor")
    return parsed


def decode_id_cursor(cursor: str) -> int:
    data = _decode(cursor)
    if len(data) != 1:
        raise InvalidValueError("invalid cursor")
    return _as_int(data[0])


def decode_time_cursor(cursor: str) -> datetime:
    data = _decode(cursor)
    if len(data) != 1:
        raise InvalidValueError("invalid cursor")
    return _as_time(data[0])


def decode_time_id_cursor(cursor: str) -> tuple[datetime, int]:
    data = _decode(cursor)
    if len(data) != 2:
        raise InvalidValueError("invalid cursor")
    return _as_time(data[0]), _as_int(data[1])

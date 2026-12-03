from datetime import UTC, datetime

import pytest

from uptime_monitor.domain.errors import InvalidValueError
from uptime_monitor.pagination import (
    build_page,
    decode_id_cursor,
    decode_time_cursor,
    decode_time_id_cursor,
    encode_cursor,
    require_aware,
    validate_limit,
)

AT = datetime(2026, 1, 1, 12, 0, 0, 123456, tzinfo=UTC)


def test_cursor_roundtrips() -> None:
    assert decode_id_cursor(encode_cursor(42)) == 42
    assert decode_time_cursor(encode_cursor(AT)) == AT
    assert decode_time_id_cursor(encode_cursor(AT, 7)) == (AT, 7)


@pytest.mark.parametrize("cursor", ["", "abc", "!!!!", encode_cursor("text"), encode_cursor(1, 2)])
def test_tampered_id_cursor_is_rejected(cursor: str) -> None:
    with pytest.raises(InvalidValueError):
        decode_id_cursor(cursor)


def test_naive_time_in_cursor_is_rejected() -> None:
    with pytest.raises(InvalidValueError):
        decode_time_cursor(encode_cursor("2026-01-01T12:00:00"))


def test_build_page_uses_extra_row_to_detect_next_page() -> None:
    page = build_page([1, 2, 3], limit=2, cursor_of=lambda n: encode_cursor(n))
    assert page.items == [1, 2]
    assert decode_id_cursor(page.next_cursor or "") == 2

    last = build_page([1, 2], limit=2, cursor_of=lambda n: encode_cursor(n))
    assert last.items == [1, 2]
    assert last.next_cursor is None


def test_limit_and_timezone_validation() -> None:
    assert validate_limit(50) == 50
    for bad in (0, 201):
        with pytest.raises(InvalidValueError):
            validate_limit(bad)
    with pytest.raises(InvalidValueError):
        require_aware(datetime(2026, 1, 1), "since")

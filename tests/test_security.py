from datetime import UTC, datetime, timedelta

import pytest

from uptime_monitor.domain.errors import AuthenticationError
from uptime_monitor.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)

SECRET = "unit-test-secret-unit-test-secret-0123"
NOW = datetime.now(UTC)


def test_password_hash_roundtrip() -> None:
    hashed = hash_password("correct-horse")
    assert hashed != "correct-horse"
    assert verify_password(hashed, "correct-horse")
    assert not verify_password(hashed, "wrong")


def test_unusable_hash_never_verifies() -> None:
    assert not verify_password("!", "anything")


def test_token_roundtrip() -> None:
    token = create_access_token(7, SECRET, timedelta(minutes=5), NOW)
    assert decode_access_token(token, SECRET) == 7


def test_expired_token_is_rejected() -> None:
    token = create_access_token(7, SECRET, timedelta(minutes=5), NOW - timedelta(hours=1))
    with pytest.raises(AuthenticationError):
        decode_access_token(token, SECRET)


def test_token_signed_with_other_secret_is_rejected() -> None:
    token = create_access_token(
        7, "another-secret-another-secret-012345", timedelta(minutes=5), NOW
    )
    with pytest.raises(AuthenticationError):
        decode_access_token(token, SECRET)

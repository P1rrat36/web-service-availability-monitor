from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session, sessionmaker

from uptime_monitor.domain.errors import AuthenticationError
from uptime_monitor.domain.models import Role, User
from uptime_monitor.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_dummy,
    verify_password,
)
from uptime_monitor.storage.database import transaction
from uptime_monitor.storage.repositories import UserRepository

Clock = Callable[[], datetime]


def _utc_now() -> datetime:
    return datetime.now(UTC)


class AuthService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        secret_key: str,
        token_ttl: timedelta,
        clock: Clock = _utc_now,
    ) -> None:
        self._session_factory = session_factory
        self._secret_key = secret_key
        self._token_ttl = token_ttl
        self._clock = clock

    @property
    def token_ttl_seconds(self) -> int:
        return int(self._token_ttl.total_seconds())

    def register(self, email: str, password: str) -> User:
        with transaction(self._session_factory) as session:
            return UserRepository(session).add(
                email.strip().lower(), hash_password(password), Role.VIEWER
            )

    def login(self, email: str, password: str) -> str:
        with transaction(self._session_factory) as session:
            found = UserRepository(session).get_with_hash(email.strip().lower())
        if found is None:
            verify_dummy(password)
            raise AuthenticationError("invalid credentials")
        user, password_hash = found
        if not verify_password(password_hash, password):
            raise AuthenticationError("invalid credentials")
        return create_access_token(user.id, self._secret_key, self._token_ttl, self._clock())

    def authenticate(self, token: str) -> User:
        user_id = decode_access_token(token, self._secret_key)
        with transaction(self._session_factory) as session:
            user = UserRepository(session).get(user_id)
        if user is None:
            raise AuthenticationError("invalid or expired token")
        return user

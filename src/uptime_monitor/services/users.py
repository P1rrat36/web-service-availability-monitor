from sqlalchemy.orm import Session, sessionmaker

from uptime_monitor.domain.errors import PermissionDeniedError
from uptime_monitor.domain.models import Role, User
from uptime_monitor.pagination import (
    Page,
    build_page,
    decode_id_cursor,
    encode_cursor,
    validate_limit,
)
from uptime_monitor.storage.database import transaction
from uptime_monitor.storage.repositories import UserRepository


class UserService:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def list_users(self, *, cursor: str | None, limit: int) -> Page[User]:
        validate_limit(limit)
        after_id = decode_id_cursor(cursor) if cursor else None
        with transaction(self._session_factory) as session:
            rows = UserRepository(session).list_page(after_id=after_id, limit=limit + 1)
        return build_page(rows, limit, lambda u: encode_cursor(u.id))

    def change_role(self, actor: User, user_id: int, role: Role) -> User:
        if actor.id == user_id:
            raise PermissionDeniedError("changing your own role is not allowed")
        with transaction(self._session_factory) as session:
            return UserRepository(session).set_role(user_id, role)

from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from uptime_monitor.domain.errors import InvalidValueError, NotFoundError, PermissionDeniedError
from uptime_monitor.domain.models import Service, Subscription, User
from uptime_monitor.pagination import (
    Page,
    build_page,
    decode_id_cursor,
    encode_cursor,
    validate_limit,
)
from uptime_monitor.storage.database import transaction
from uptime_monitor.storage.repositories import ServiceRepository, SubscriptionRepository


def _service_id(service: Service) -> int:
    if service.id is None:
        raise InvalidValueError("service must be persisted")
    return service.id


def _ensure_owner(actor: User, service: Service) -> None:
    if service.owner_id != actor.id:
        raise PermissionDeniedError("only the owner of the service can modify it")


class ServiceCatalog:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def create(self, actor: User, service: Service) -> Service:
        with transaction(self._session_factory) as session:
            return ServiceRepository(session).add(service, owner_id=actor.id)

    def get(self, service_id: int) -> Service:
        with transaction(self._session_factory) as session:
            service = ServiceRepository(session).get(service_id)
        if service is None:
            raise NotFoundError("service not found")
        return service

    def list_services(
        self,
        *,
        name_contains: str | None,
        is_active: bool | None,
        cursor: str | None,
        limit: int,
    ) -> Page[Service]:
        validate_limit(limit)
        after_id = decode_id_cursor(cursor) if cursor else None
        with transaction(self._session_factory) as session:
            rows = ServiceRepository(session).list_page(
                name_contains=name_contains,
                is_active=is_active,
                after_id=after_id,
                limit=limit + 1,
            )
        return build_page(rows, limit, lambda s: encode_cursor(_service_id(s)))

    def update(self, actor: User, service_id: int, changes: Mapping[str, Any]) -> Service:
        with transaction(self._session_factory) as session:
            repo = ServiceRepository(session)
            current = repo.get_for_update(service_id)
            if current is None:
                raise NotFoundError("service not found")
            _ensure_owner(actor, current)
            return repo.save(replace(current, **changes))

    def delete(self, actor: User, service_id: int) -> None:
        with transaction(self._session_factory) as session:
            repo = ServiceRepository(session)
            current = repo.get_for_update(service_id)
            if current is None:
                raise NotFoundError("service not found")
            _ensure_owner(actor, current)
            repo.delete(service_id)

    def subscribe(self, user: User, service_id: int, notify_on_incident: bool) -> Subscription:
        with transaction(self._session_factory) as session:
            if ServiceRepository(session).get(service_id) is None:
                raise NotFoundError("service not found")
            return SubscriptionRepository(session).upsert(user.id, service_id, notify_on_incident)

    def unsubscribe(self, user: User, service_id: int) -> None:
        with transaction(self._session_factory) as session:
            if not SubscriptionRepository(session).remove(user.id, service_id):
                raise NotFoundError("subscription not found")

    def list_subscriptions(self, user: User) -> list[Subscription]:
        with transaction(self._session_factory) as session:
            return SubscriptionRepository(session).list_for_user(user.id)

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from uptime_monitor.api.app import create_app
from uptime_monitor.config import Settings, get_settings
from uptime_monitor.domain.models import Role, Service
from uptime_monitor.storage.database import transaction
from uptime_monitor.storage.models import Base, UserModel
from uptime_monitor.storage.repositories import ServiceRepository


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    url = get_settings().test_database_url
    if url is None:
        pytest.fail("TEST_DATABASE_URL is not set (run: docker compose up -d db-test)")
    database = make_url(url).database
    if database is None or not database.endswith("_test"):
        pytest.fail("refusing to run against a database whose name does not end with _test")

    engine = create_engine(url)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    connection = engine.connect()
    outer = connection.begin()
    session = Session(connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        outer.rollback()
        connection.close()


@pytest.fixture
def session_factory(engine: Engine) -> Iterator[sessionmaker[Session]]:
    factory = sessionmaker(engine, expire_on_commit=False)
    yield factory
    with engine.begin() as connection:
        for table in reversed(Base.metadata.sorted_tables):
            connection.execute(table.delete())


@pytest.fixture
def service_id(session_factory: sessionmaker[Session]) -> int:
    with transaction(session_factory) as session:
        owner = UserModel(email="owner@example.com", password_hash="x", role=Role.OWNER)
        session.add(owner)
        session.flush()
        saved = ServiceRepository(session).add(
            Service(name="API", url="https://example.com/health", failure_threshold=3),
            owner_id=owner.id,
        )
    assert saved.id is not None
    return saved.id


@pytest.fixture
def settings() -> Settings:
    return Settings(
        database_url="unused",
        test_database_url=None,
        secret_key=SecretStr("test-secret-key-test-secret-key-0123456789"),
        access_token_ttl_minutes=5,
    )


@pytest.fixture
def app(settings: Settings, session_factory: sessionmaker[Session]) -> FastAPI:
    return create_app(settings, session_factory)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client

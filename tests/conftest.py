from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from voiceguard.db.base import Base
from voiceguard.db.session import get_db
from voiceguard.main import create_app
from voiceguard.services.policy_service import seed_policies


@pytest.fixture()
def db_session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[Session, None, None]:
    monkeypatch.setenv("HF_ENABLED", "false")
    monkeypatch.setenv("GEMINI_ENABLED", "false")
    from voiceguard.config import get_settings
    get_settings.cache_clear()

    db_file = tmp_path / "test_voiceguard.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def _fk_pragma(dbapi_connection, connection_record):  # type: ignore[no-untyped-def]
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    session = TestingSession()
    seed_policies(session)
    try:
        yield session
    finally:
        session.close()
        engine.dispose()
        get_settings.cache_clear()


@pytest.fixture()
def api_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    db_file = tmp_path / "api_test.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    monkeypatch.setenv("AUTO_SEED_DEMO", "false")
    monkeypatch.setenv("QUEUE_BACKEND", "inline")
    monkeypatch.setenv("HF_ENABLED", "false")
    monkeypatch.setenv("GEMINI_ENABLED", "false")

    from voiceguard.config import get_settings
    from voiceguard.db.session import get_engine, get_session_factory

    get_settings.cache_clear()
    get_engine.cache_clear()

    engine = get_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(bind=engine)
    TestingSession = get_session_factory(f"sqlite:///{db_file}")

    with TestingSession() as s:
        seed_policies(s)

    def _override_get_db() -> Generator[Session, None, None]:
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as client:
        yield client

    get_settings.cache_clear()
    get_engine.cache_clear()

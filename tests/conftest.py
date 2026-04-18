from __future__ import annotations

from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient


@pytest.fixture
def test_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    database_path = tmp_path / "test.db"
    artifacts_path = tmp_path / "artifacts"

    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{database_path}")
    monkeypatch.setenv("ARTIFACTS_ROOT", str(artifacts_path))
    monkeypatch.setenv("RUN_JOBS_INLINE", "true")
    monkeypatch.setenv("AUTO_CREATE_SCHEMA", "true")

    from app.config import get_settings
    from app.db import get_engine, get_session_factory

    get_settings.cache_clear()
    get_engine.cache_clear()
    get_session_factory.cache_clear()

    yield

    get_settings.cache_clear()
    get_engine.cache_clear()
    get_session_factory.cache_clear()


@pytest.fixture
async def db_session(test_env: None):
    from app.db import get_session_factory, init_db

    await init_db()
    async with get_session_factory()() as session:
        yield session


@pytest.fixture
async def client(test_env: None):
    from app.main import create_app

    app = create_app()
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as async_client:
            yield async_client

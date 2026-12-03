from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient

from app.database import get_db, get_session_factory
from app.main import create_app
from app.models import Base
from app.settings import get_settings


@pytest.fixture
def client(monkeypatch, tmp_path) -> Generator[TestClient, None, None]:
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv("AUTH_SECRET", "test-secret-that-is-at-least-32-characters-long")
    monkeypatch.setenv("STORAGE_BUCKET", "test-policies")
    get_settings.cache_clear()
    get_session_factory.cache_clear()

    session_factory = get_session_factory()
    engine = session_factory.kw["bind"]
    Base.metadata.create_all(engine)

    def override_get_db():
        with session_factory() as session:
            yield session

    application = create_app(check_storage=False)
    application.dependency_overrides[get_db] = override_get_db
    with TestClient(application, base_url="https://testserver") as test_client:
        yield test_client
    application.dependency_overrides.clear()
    Base.metadata.drop_all(engine)
    engine.dispose()
    get_session_factory.cache_clear()
    get_settings.cache_clear()

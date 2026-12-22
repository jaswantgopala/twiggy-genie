import os

# Must run before the app is imported, so tests never touch your real database.
os.environ["DATABASE_URL"] = "sqlite://"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import eval_limiter, login_limiter
from app.db import Base, get_db
from app.main import app


@pytest.fixture
def sessions():
    """A new, empty in-memory database for every test."""
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    yield sessionmaker(engine, expire_on_commit=False)
    engine.dispose()


@pytest.fixture
def client(sessions):
    def test_db():
        with sessions() as session:
            yield session

    app.dependency_overrides[get_db] = test_db
    login_limiter.calls.clear()
    eval_limiter.calls.clear()
    yield TestClient(app)
    app.dependency_overrides.clear()
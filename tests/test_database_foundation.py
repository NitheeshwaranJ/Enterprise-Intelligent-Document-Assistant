
import pytest
from types import SimpleNamespace

from app.db.base import Base
from app.db.session import get_engine


def test_declarative_base_exists():
    assert Base is not None
    assert hasattr(Base, "metadata")


def test_database_connection_requires_configuration(monkeypatch):
    # Simulate a missing DATABASE_URL, even when .env exists.
    monkeypatch.setattr(
        "app.db.session.settings",
        SimpleNamespace(database_url=None),
    )

    # Prevent a previously cached engine from affecting this test.
    get_engine.cache_clear()

    try:
        with pytest.raises(
            RuntimeError,
            match="DATABASE_URL is not configured",
        ):
            get_engine()
    finally:
        get_engine.cache_clear()

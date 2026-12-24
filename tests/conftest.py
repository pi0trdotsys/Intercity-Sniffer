import pytest


@pytest.fixture(autouse=True)
def polski(monkeypatch):
    """Testy nie zależą od INTERCITY_LANG z komputera, na którym działają."""
    monkeypatch.delenv("INTERCITY_LANG", raising=False)

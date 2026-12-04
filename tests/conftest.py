import pytest


@pytest.fixture(autouse=True)
def _ml_shadow_off_by_default(monkeypatch, request):
    """The DATACAT-ML shadow record is exercised in tests/test_ml_shadow.py; other tests compare exact analyses."""
    if request.node.get_closest_marker("ml_shadow") is None:
        monkeypatch.setenv("ML_SHADOW_ENABLED", "0")


def pytest_configure(config):
    config.addinivalue_line("markers", "ml_shadow: run with the DATACAT-ML shadow scorer enabled")

import pytest

from app.core.config import (
    ALLOWED_APP_ENVIRONMENTS,
    Settings,
    _get_app_env,
)


@pytest.mark.parametrize(
    "environment",
    sorted(ALLOWED_APP_ENVIRONMENTS),
)
def test_accepts_allowed_app_environments(environment):
    assert _get_app_env({"APP_ENV": environment}) == environment


def test_normalizes_app_environment():
    assert _get_app_env({"APP_ENV": " DEVELOPMENT "}) == "development"


@pytest.mark.parametrize(
    "environment",
    [
        {},
        {"APP_ENV": ""},
        {"APP_ENV": "   "},
    ],
)
def test_rejects_missing_or_blank_app_environment(environment):
    with pytest.raises(RuntimeError, match="APP_ENV must be explicitly configured"):
        _get_app_env(environment)


@pytest.mark.parametrize(
    "environment",
    [
        "dev",
        "local",
        "prod",
        "unknown",
        "development;production",
    ],
)
def test_rejects_invalid_app_environment(environment):
    with pytest.raises(RuntimeError, match="Invalid APP_ENV value"):
        _get_app_env({"APP_ENV": environment})


def test_settings_object_has_safe_default_environment():
    assert Settings().app_env == "production"

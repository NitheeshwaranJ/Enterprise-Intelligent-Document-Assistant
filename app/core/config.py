
import os
from dataclasses import dataclass
from typing import Mapping

from dotenv import load_dotenv

load_dotenv()

ALLOWED_APP_ENVIRONMENTS = frozenset({
    "development",
    "testing",
    "staging",
    "production",
})


def _get_app_env(
    environ: Mapping[str, str] | None = None,
) -> str:
    source = os.environ if environ is None else environ
    raw_value = source.get("APP_ENV")

    if raw_value is None or not raw_value.strip():
        raise RuntimeError(
            "APP_ENV must be explicitly configured. "
            "Allowed values: development, testing, staging, production."
        )

    app_env = raw_value.strip().lower()

    if app_env not in ALLOWED_APP_ENVIRONMENTS:
        raise RuntimeError(
            "Invalid APP_ENV value. "
            "Allowed values: development, testing, staging, production."
        )

    return app_env


def _get_jwt_secret(
    environ: Mapping[str, str] | None = None,
) -> str:
    source = os.environ if environ is None else environ
    secret = source.get("JWT_SECRET_KEY", "")

    if len(secret) < 32:
        raise RuntimeError(
            "JWT_SECRET_KEY must be configured and contain "
            "at least 32 characters."
        )

    return secret


@dataclass(frozen=True)
class Settings:
    app_name: str = "Enterprise Intelligent Document Assistant"
    database_url: str | None = None
    app_env: str = "production"
    dev_user_email: str = "developer@eida.local"
    jwt_secret_key: str | None = None
    jwt_access_token_minutes: int = 30

    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.5-flash"
    gemini_max_output_tokens: int = 1500


settings = Settings(
    database_url=os.getenv("DATABASE_URL"),
    app_env=_get_app_env(),
    dev_user_email=os.getenv(
        "DEV_USER_EMAIL",
        "developer@eida.local",
    ),
    jwt_secret_key=_get_jwt_secret(),
    jwt_access_token_minutes=int(
        os.getenv("JWT_ACCESS_TOKEN_MINUTES", "30")
    ),
    gemini_api_key=os.getenv("GEMINI_API_KEY"),
    gemini_model=os.getenv(
        "GEMINI_MODEL",
        "gemini-2.5-flash",
    ),
    gemini_max_output_tokens=int(
        os.getenv("GEMINI_MAX_OUTPUT_TOKENS", "1500")
    ),
)

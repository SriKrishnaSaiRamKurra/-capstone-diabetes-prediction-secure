"""
config.py
Application configuration for different environments.
"""

import os
import secrets
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
ROOT_DIR = BASE_DIR.parent

# Load backend/.env first, then root .env if present (do not override real OS env vars)
load_dotenv(BASE_DIR / ".env")
load_dotenv(ROOT_DIR / ".env")

WEAK_SECRET_KEYS = {
    "",
    "dev-secret-key-change-in-production",
    "change-in-production-secret-key",
    "replace-with-64-char-random-hex",
    "secret",
    "changeme",
}


def _env_bool(name: str, default: bool) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


class Config:
    """Base configuration shared across all environments."""
    ENV_NAME = os.getenv("FLASK_ENV", "development").strip().lower()
    # Never hardcode a known secret; use random ephemeral key only for local dev/test fallback
    SECRET_KEY = os.getenv("SECRET_KEY") or secrets.token_hex(32)
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    MODEL_DIR = os.getenv("MODEL_DIR", "saved_models/")
    CORS_ORIGIN = os.getenv("CORS_ORIGIN", "http://localhost:3000")

    # Request size & rate limiting defaults
    MAX_CONTENT_LENGTH = int(os.getenv("MAX_CONTENT_LENGTH", 1024 * 1024))  # 1 MB
    RATELIMIT_ENABLED = _env_bool("RATELIMIT_ENABLED", True)
    RATELIMIT_STORAGE_URI = os.getenv("RATELIMIT_STORAGE_URI", "memory://")
    RATELIMIT_HEADERS_ENABLED = True

    # Secure session cookie defaults
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _env_bool("SESSION_COOKIE_SECURE", False)


class DevelopmentConfig(Config):
    """Development environment configuration."""
    DEBUG = True
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL", "sqlite:///predictions.db")


class ProductionConfig(Config):
    """Production environment configuration."""
    DEBUG = False
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL", "sqlite:///predictions.db")
    SESSION_COOKIE_SECURE = _env_bool("SESSION_COOKIE_SECURE", True)
    PREFERRED_URL_SCHEME = "https"


# Map environment name to config class
config_map = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
}


def get_config():
    env = os.getenv("FLASK_ENV", "development").strip().lower()
    return config_map.get(env, DevelopmentConfig)


def validate_production_config(app_config: dict) -> None:
    """Fail fast in production if SECRET_KEY is missing, weak, or too short."""
    if app_config.get("TESTING"):
        return
    env = os.getenv("FLASK_ENV", "development").strip().lower()
    if env == "production":
        raw_secret = os.getenv("SECRET_KEY", "").strip()
        if raw_secret in WEAK_SECRET_KEYS or len(raw_secret) < 32:
            raise RuntimeError(
                "Insecure configuration: SECRET_KEY must be set to a strong random "
                "value (at least 32 characters) in production."
            )

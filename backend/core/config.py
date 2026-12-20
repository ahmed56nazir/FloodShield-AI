import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parents[2]
ENV_FILE = BASE_DIR / ".env"

# Load local .env if present without overriding explicit process env vars.
if ENV_FILE.exists():
    load_dotenv(ENV_FILE, override=False)

DEFAULT_DB_PATH = BASE_DIR / "backend" / "database" / "floodshield.db"


def get_app_env() -> str:
    return os.getenv("APP_ENV", "development").strip().lower()


def is_production() -> bool:
    return get_app_env() == "production"


def get_db_path() -> Path:
    custom = os.getenv("FLOODSHIELD_DB_PATH", "").strip()
    return Path(custom) if custom else DEFAULT_DB_PATH


def get_session_ttl_minutes() -> int:
    try:
        value = int(os.getenv("SESSION_TTL_MINUTES", "480"))
        return max(5, min(value, 1440))
    except ValueError:
        return 480


def get_rate_limit_max_attempts() -> int:
    try:
        value = int(os.getenv("LOGIN_RATE_LIMIT_MAX_ATTEMPTS", "5"))
        return max(1, min(value, 50))
    except ValueError:
        return 5


def get_rate_limit_window_seconds() -> int:
    try:
        value = int(os.getenv("LOGIN_RATE_LIMIT_WINDOW_SECONDS", "900"))
        return max(30, min(value, 3600))
    except ValueError:
        return 900


def get_cors_origins() -> list[str]:
    raw = os.getenv(
        "CORS_ORIGINS",
        "http://localhost:8501,http://127.0.0.1:8501"
    )
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


def get_groq_api_key() -> str:
    return os.getenv("GROQ_API_KEY", "").strip()


def get_groq_model() -> str:
    return os.getenv("GROQ_MODEL", "llama-3.1-8b-instant").strip() or "llama-3.1-8b-instant"

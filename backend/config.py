import os

from dotenv import load_dotenv

load_dotenv()


def _required(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"{name} must be configured in the environment")
    if (
        value.strip().lower().startswith("replace_with_")
        or "change_me" in value.lower()
    ):
        raise RuntimeError(f"{name} still contains an example placeholder")
    return value


DATABASE_URL = _required("DATABASE_URL")
JWT_SECRET = _required("JWT_SECRET")
ADMIN_SECRET = _required("ADMIN_SECRET")


def _positive_int(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError as exc:
        raise RuntimeError(f"{name} must be a positive integer") from exc
    if value <= 0:
        raise RuntimeError(f"{name} must be a positive integer")
    return value


if len(JWT_SECRET) < 32:
    raise RuntimeError("JWT_SECRET must contain at least 32 characters")
if len(ADMIN_SECRET) < 16:
    raise RuntimeError("ADMIN_SECRET must contain at least 16 characters")

JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = _positive_int("ACCESS_TOKEN_EXPIRE_MINUTES", 60)
MAX_UPLOAD_BYTES = _positive_int("MAX_UPLOAD_BYTES", 10 * 1024 * 1024)
DEFAULT_ADMIN_NAME = os.getenv("DEFAULT_ADMIN_NAME", "Skillora Admin")
DEFAULT_ADMIN_EMAIL = os.getenv("DEFAULT_ADMIN_EMAIL")
DEFAULT_ADMIN_PASSWORD = os.getenv("DEFAULT_ADMIN_PASSWORD")
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]

DEBUG_MODE = os.getenv("DEBUG_MODE", "false").strip().lower() == "true"
RESUME_RETENTION_DAYS = _positive_int("RESUME_RETENTION_DAYS", 365)
MALWARE_SCAN_REQUIRED = os.getenv(
    "MALWARE_SCAN_REQUIRED",
    "false",
).strip().lower() == "true"
RATE_LIMIT_PER_MINUTE = _positive_int("RATE_LIMIT_PER_MINUTE", 60)

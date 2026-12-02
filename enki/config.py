"""Settings, read once from the environment (see .env.example)."""
import os
from pathlib import Path


def _int(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


def _bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, "1" if default else "0").strip().lower() in ("1", "true", "yes", "on")


DATA_DIR = Path(os.environ.get("ENKI_DATA_DIR", "./data")).resolve()
DB_PATH = DATA_DIR / "enki.db"

# Public URL, used in emails and OAuth callbacks (no trailing slash).
BASE_URL = os.environ.get("ENKI_BASE_URL", "http://localhost:8090").rstrip("/")
HTTPS = _bool("ENKI_HTTPS")
SECRET = os.environ.get("ENKI_SECRET", "")
TZ = os.environ.get("ENKI_TZ", "").strip()

# The owner: the only account with full rights that nobody else can edit, demote or delete.
# Created at first start, while no account exists.
OWNER_USERNAME = os.environ.get("ENKI_OWNER_USERNAME", "owner").strip()
OWNER_EMAIL = os.environ.get("ENKI_OWNER_EMAIL", "").strip()
OWNER_NAME = os.environ.get("ENKI_OWNER_NAME", "Owner").strip()
OWNER_PASSWORD = os.environ.get("ENKI_OWNER_PASSWORD", "")

# Outgoing mail. Empty host = emails are not sent; invitation links are shown to the admin instead.
SMTP_HOST = os.environ.get("ENKI_SMTP_HOST", "").strip()
SMTP_PORT = _int("ENKI_SMTP_PORT", 587)
SMTP_USER = os.environ.get("ENKI_SMTP_USER", "")
SMTP_PASSWORD = os.environ.get("ENKI_SMTP_PASSWORD", "")
SMTP_FROM = os.environ.get("ENKI_SMTP_FROM", "ENKI <no-reply@localhost>")
SMTP_TLS = os.environ.get("ENKI_SMTP_TLS", "starttls").strip().lower()  # starttls | ssl | none

# GitHub App installed on the organization (see README, "GitHub App setup").
GITHUB_ORG = os.environ.get("ENKI_GITHUB_ORG", "").strip()
GITHUB_APP_ID = os.environ.get("ENKI_GITHUB_APP_ID", "").strip()
GITHUB_APP_KEY_FILE = os.environ.get("ENKI_GITHUB_APP_KEY_FILE", "").strip()
GITHUB_CLIENT_ID = os.environ.get("ENKI_GITHUB_CLIENT_ID", "").strip()
GITHUB_CLIENT_SECRET = os.environ.get("ENKI_GITHUB_CLIENT_SECRET", "").strip()
# Repositories are named <prefix>-<assignment>-<firstname.lastname>, teams <prefix>-<assignment>.
REPO_PREFIX = os.environ.get("ENKI_REPO_PREFIX", "AI-ENKI").strip()

# Shared secret with Agora: it signs the test results it publishes to students (HMAC-SHA256).
AGORA_SECRET = os.environ.get("ENKI_AGORA_SECRET", "")

# Exam room compiler: Docker image with bash, gcc and valgrind (Agora's runner image works), and how many
# runs go at once on the server. Empty image = no compiler, even for exams that allow it.
RUN_IMAGE = os.environ.get("ENKI_RUN_IMAGE", "").strip()
RUN_PARALLEL = _int("ENKI_RUN_PARALLEL", 4)

SESSION_DAYS = _int("ENKI_SESSION_DAYS", 14)
INVITE_HOURS = _int("ENKI_INVITE_HOURS", 72)


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)

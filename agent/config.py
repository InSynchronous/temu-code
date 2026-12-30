"""Configuration and paths for the TemuBot agent."""

from __future__ import annotations

import math
import os
import re
import secrets
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AGENT_DIR = Path(__file__).resolve().parent
IDENTITY_DIR = AGENT_DIR / "identity"
SKILLS_DIR = AGENT_DIR / "skills"
DEFAULT_MODEL_API = "https://opencode.ai/inference/go/openai/v1/chat/completions"
FREE_MODEL_API = "https://opencode.ai/inference/openai/v1/chat/completions"
DEFAULT_MODEL = "deepseek-v4.1-flash-free"
DEFAULT_PROGRESS_MODEL = "deepseek-v4.1-flash-free"
DEFAULT_CODING_MODEL = "opencode/deepseek-v4.1-flash-free"
DEFAULT_SECRETARY_MODEL = "deepseek-v4.1-flash-free"
# Served via the Go endpoint with the account key, not the public free
# endpoint. The old -free slug here was deprecated by the gateway.
GO_FREE_MODELS = {"muse-ember-1.1"}


def load_env():
    path = ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


load_env()


def dispatch_home():
    return Path(os.environ.get("DISPATCH_HOME") or (Path.home() / ".dispatch")).expanduser()


def agent_home():
    return Path(os.environ.get("DISPATCH_AGENT_HOME") or (dispatch_home() / "agent")).expanduser()


def db_path():
    return agent_home() / "agent.db"


def token_path():
    return agent_home() / "agent.token"


def workspaces_dir():
    return Path(os.environ.get("DISPATCH_WORKSPACES") or (dispatch_home() / "workspaces")).expanduser()


def media_dir():
    return dispatch_home() / "agent" / "uploads"


def ensure_dirs():
    home = agent_home()
    home.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(home, 0o700)
    except OSError:
        pass
    workspaces_dir().mkdir(parents=True, exist_ok=True)
    media_dir().mkdir(parents=True, exist_ok=True)
    return home


def agent_token(create=True):
    env = os.environ.get("DISPATCH_AGENT_TOKEN")
    if env:
        return env.strip()
    ensure_dirs()
    path = token_path()
    if path.exists():
        value = path.read_text().strip()
        if value:
            return value
    if not create:
        return ""
    value = secrets.token_urlsafe(32)
    path.write_text(value + "\n")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return value


def port():
    try:
        return int(os.environ.get("AGENT_PORT") or 8792)
    except ValueError:
        return 8792


def dispatch_url():
    return (os.environ.get("DISPATCH_URL") or "http://127.0.0.1:8789").rstrip("/")


def normalize_model_url(raw):
    raw = (raw or DEFAULT_MODEL_API).strip()
    trimmed = raw.rstrip("/")
    if trimmed.endswith("/chat/completions"):
        return trimmed
    if trimmed.endswith("/v1"):
        return trimmed + "/chat/completions"
    return trimmed + "/v1/chat/completions"


def is_free_model(name):
    return str(name or "").strip().lower().endswith("-free")


def is_go_model(name):
    slug = str(name or "").strip().lower().rsplit("/", 1)[-1]
    return slug in GO_FREE_MODELS


def model_name():
    return os.environ.get("DISPATCH_MODEL") or DEFAULT_MODEL


MODEL_ALIASES = {
    "deepseek": "deepseek-v4.1-flash",
    "deepseek-flash": "deepseek-v4.1-flash",
    "deepseek-4.1-flash": "deepseek-v4.1-flash",
    "deepseek-v4.1": "deepseek-v4.1-flash",
    "deepseek-v4.1-flash": "deepseek-v4.1-flash",
    "deepseek-free": "deepseek-v4.1-flash-free",
    "deepseek-4.1-flash-free": "deepseek-v4.1-flash-free",
    "deepseek4.1flashfree": "deepseek-v4.1-flash-free",
    "deepseek-v4.1-flash-free": "deepseek-v4.1-flash-free",
    "muse": "muse-ember-1.1",
    "muse-ember": "muse-ember-1.1",
    "muse-ember-1.1": "muse-ember-1.1",
    "muse-free": "muse-ember-1.1-free",
}


def resolve_model_alias(raw):
    slug = str(raw or "").strip().lower()
    for prefix in ("opencode-go/", "opencode/"):
        if slug.startswith(prefix):
            slug = slug[len(prefix):]
            break
    if slug in MODEL_ALIASES:
        return MODEL_ALIASES[slug]
    if re.fullmatch(r"[a-z0-9][a-z0-9._-]{1,80}", slug):
        return slug
    return None


def model_url(model=None):
    raw = os.environ.get("DISPATCH_MODEL_URL") or os.environ.get("HARNESS_MODEL_URL")
    if raw:
        return normalize_model_url(raw)
    name = model or model_name()
    if is_go_model(name):
        return normalize_model_url(DEFAULT_MODEL_API)
    if is_free_model(name):
        return FREE_MODEL_API
    return normalize_model_url(DEFAULT_MODEL_API)


def model_key(model=None):
    direct = os.environ.get("DISPATCH_MODEL_KEY") or os.environ.get("HARNESS_MODEL_KEY")
    if direct:
        return direct
    if os.environ.get("DISPATCH_MODEL_URL") or os.environ.get("HARNESS_MODEL_URL"):
        return os.environ.get("HARNESS_MODEL_KEY") or "local"
    name = model or model_name()
    if is_free_model(name) and not is_go_model(name):
        return "public"
    try:
        harness_dir = str(ROOT / "harness")
        if harness_dir not in sys.path:
            sys.path.insert(0, harness_dir)
        import triage  # noqa: PLC0415

        return triage.api_key()
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"Set OPENCODE_API_KEY or DISPATCH_MODEL_KEY: {exc}") from exc


def allowed_roots():
    raw = os.environ.get("DISPATCH_ALLOWED_ROOTS")
    if raw is not None:
        roots = [Path(part.strip()).expanduser().resolve() for part in raw.split(",") if part.strip()]
        return roots
    return [workspaces_dir().resolve()]


def telegram_token():
    return os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()


def telegram_allowed_users():
    raw = os.environ.get("TELEGRAM_ALLOWED_USER_IDS", "")
    return {part.strip() for part in raw.split(",") if part.strip()}


def telegram_allowed_usernames():
    raw = os.environ.get("TELEGRAM_ALLOWED_USERNAMES", "")
    return {
        " ".join(part.strip().lower().lstrip("@").split())
        for part in raw.split(",")
        if part.strip()
    }


def telegram_api_base():
    return (os.environ.get("TELEGRAM_API_BASE") or "https://api.telegram.org").rstrip("/")


def secretary_enabled():
    raw = os.environ.get("DISPATCH_SECRETARY_ENABLED", "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def _env_int(name, default):
    try:
        return max(1, int(os.environ.get(name) or default))
    except ValueError:
        return default


def secretary_rate_per_minute():
    return _env_int("DISPATCH_SECRETARY_RATE_PER_MINUTE", 5)


def secretary_rate_per_day():
    return _env_int("DISPATCH_SECRETARY_RATE_PER_DAY", 30)


def secretary_max_chars():
    return _env_int("DISPATCH_SECRETARY_MAX_CHARS", 1000)


def secretary_new_peers_per_day():
    return _env_int("DISPATCH_SECRETARY_NEW_PEERS_PER_DAY", 5)


def secretary_model():
    raw = (os.environ.get("DISPATCH_SECRETARY_MODEL") or DEFAULT_SECRETARY_MODEL).strip()
    return raw or DEFAULT_SECRETARY_MODEL


def coding_model():
    raw = (os.environ.get("DISPATCH_CODING_MODEL") or DEFAULT_CODING_MODEL).strip()
    return raw or DEFAULT_CODING_MODEL


def context_limit_tokens():
    return _env_int("DISPATCH_CONTEXT_LIMIT_TOKENS", 100000)


def progress_model():
    raw = (os.environ.get("DISPATCH_PROGRESS_MODEL") or DEFAULT_PROGRESS_MODEL).strip()
    return raw or DEFAULT_PROGRESS_MODEL


def progress_timeout_seconds():
    raw = os.environ.get("DISPATCH_PROGRESS_TIMEOUT_SECONDS")
    if raw is None or not str(raw).strip():
        return 6.0
    try:
        return max(0.2, min(15.0, float(raw)))
    except ValueError:
        return 6.0


def heartbeat_seconds():
    raw = os.environ.get("DISPATCH_HEARTBEAT_SECONDS")
    if raw is None or not str(raw).strip():
        return 75.0
    try:
        return max(0.2, min(600.0, float(raw)))
    except ValueError:
        return 75.0


def job_heartbeat_seconds():
    raw = os.environ.get("DISPATCH_JOB_HEARTBEAT_SECONDS")
    if raw is None or not str(raw).strip():
        return 5.0
    try:
        return max(0.1, min(60.0, float(raw)))
    except ValueError:
        return 5.0


def _bounded_float(name, default, low, high):
    raw = os.environ.get(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    if not math.isfinite(value):
        return default
    return max(low, min(high, value))


def supervisor_enabled():
    raw = (os.environ.get("DISPATCH_SUPERVISOR") or "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def supervisor_check_seconds():
    return _bounded_float("DISPATCH_SUPERVISOR_CHECK_SECONDS", 20.0, 0.02, 600.0)


def supervisor_poll_seconds():
    return _bounded_float("DISPATCH_SUPERVISOR_POLL_SECONDS", 0.25, 0.02, 5.0)


def supervisor_scope_seconds():
    return _bounded_float("DISPATCH_SUPERVISOR_SCOPE_SECONDS", 1.0, 0.02, 30.0)


def supervisor_max_turns():
    try:
        return max(1, min(20, int(os.environ.get("DISPATCH_SUPERVISOR_MAX_TURNS") or 6)))
    except ValueError:
        return 6


def supervisor_max_interrupts():
    try:
        return max(0, min(20, int(os.environ.get("DISPATCH_SUPERVISOR_MAX_INTERRUPTS") or 4)))
    except ValueError:
        return 4


def supervisor_timeout_seconds():
    return _bounded_float("DISPATCH_SUPERVISOR_TIMEOUT_SECONDS", 20.0, 2.0, 90.0)


def job_timeout_seconds():
    return _bounded_float("DISPATCH_JOB_TIMEOUT", 900.0, 0.1, 86400.0)


def model_attempts():
    raw = os.environ.get("DISPATCH_MODEL_ATTEMPTS")
    if raw is None or not str(raw).strip():
        return 4
    try:
        return max(1, min(8, int(raw)))
    except ValueError:
        return 4


def model_retry_base_seconds():
    return _bounded_float("DISPATCH_MODEL_RETRY_BASE_SECONDS", 1.0, 0.05, 10.0)


def model_retry_max_seconds():
    return _bounded_float("DISPATCH_MODEL_RETRY_MAX_SECONDS", 30.0, 0.5, 120.0)


def model_run_retries():
    raw = os.environ.get("DISPATCH_MODEL_RUN_RETRIES")
    if raw is None or not str(raw).strip():
        return 2
    try:
        return max(0, min(10, int(raw)))
    except ValueError:
        return 2


def model_run_retry_seconds():
    return _bounded_float("DISPATCH_MODEL_RUN_RETRY_SECONDS", 15.0, 1.0, 300.0)


def proactive_enabled():
    raw = (os.environ.get("DISPATCH_PROACTIVE_ENABLED") or "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def proactive_tick_seconds():
    return _bounded_float("DISPATCH_PROACTIVE_TICK_SECONDS", 30.0, 0.05, 3600.0)


def proactive_check_interval_minutes():
    return _bounded_float("DISPATCH_PROACTIVE_CHECK_INTERVAL_MINUTES", 60.0, 0.0, 1440.0)


def proactive_min_idle_minutes():
    return _bounded_float("DISPATCH_PROACTIVE_MIN_IDLE_MINUTES", 180.0, 0.0, 10080.0)


def proactive_min_gap_hours():
    return _bounded_float("DISPATCH_PROACTIVE_MIN_GAP_HOURS", 12.0, 0.0, 720.0)


def proactive_max_per_day():
    try:
        return max(1, min(10, int(os.environ.get("DISPATCH_PROACTIVE_MAX_PER_DAY") or 1)))
    except ValueError:
        return 1


def proactive_hours_start():
    return int(_bounded_float("DISPATCH_PROACTIVE_HOURS_START", 9.0, 0.0, 24.0))


def proactive_hours_end():
    return int(_bounded_float("DISPATCH_PROACTIVE_HOURS_END", 23.0, 0.0, 24.0))


def proactive_model():
    raw = (os.environ.get("DISPATCH_PROACTIVE_MODEL") or progress_model()).strip()
    return raw or progress_model()


def proactive_timeout_seconds():
    return _bounded_float("DISPATCH_PROACTIVE_TIMEOUT_SECONDS", 20.0, 2.0, 90.0)


def email_alerts_enabled():
    raw = (os.environ.get("DISPATCH_EMAIL_ALERTS_ENABLED") or "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def email_poll_seconds():
    return _bounded_float("DISPATCH_EMAIL_POLL_SECONDS", 300.0, 1.0, 3600.0)


def email_query():
    raw = os.environ.get("DISPATCH_EMAIL_QUERY")
    if raw is None or not str(raw).strip():
        return "is:unread in:inbox newer_than:2d -category:promotions -category:social"
    return str(raw).strip()


def email_max_results():
    try:
        return max(1, min(50, int(os.environ.get("DISPATCH_EMAIL_MAX_RESULTS") or 20)))
    except ValueError:
        return 20


def email_max_alerts_per_poll():
    try:
        return max(1, min(10, int(os.environ.get("DISPATCH_EMAIL_MAX_ALERTS") or 3)))
    except ValueError:
        return 3


def email_timeout_seconds():
    return _bounded_float("DISPATCH_EMAIL_TIMEOUT_SECONDS", 60.0, 5.0, 180.0)


def email_model():
    raw = (os.environ.get("DISPATCH_EMAIL_MODEL") or model_name()).strip()
    return raw or model_name()


def composio_bin():
    raw = (os.environ.get("DISPATCH_COMPOSIO_BIN") or "").strip()
    if raw:
        return raw
    found = shutil.which("composio")
    if found:
        return found
    candidate = Path.home() / ".composio" / "composio"
    return str(candidate) if candidate.is_file() else ""


def needs_alerts_enabled():
    raw = (os.environ.get("DISPATCH_NEEDS_ALERTS_ENABLED") or "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def needs_poll_seconds():
    return _bounded_float("DISPATCH_NEEDS_POLL_SECONDS", 30.0, 0.2, 3600.0)


def needs_max_alerts_per_poll():
    try:
        return max(1, min(20, int(os.environ.get("DISPATCH_NEEDS_MAX_ALERTS") or 5)))
    except ValueError:
        return 5


def news_alerts_enabled():
    raw = (os.environ.get("DISPATCH_NEWS_ALERTS_ENABLED") or "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def news_poll_seconds():
    return _bounded_float("DISPATCH_NEWS_POLL_SECONDS", 180.0, 0.2, 3600.0)


def news_max_age_minutes():
    return _bounded_float("DISPATCH_NEWS_MAX_AGE_MINUTES", 360.0, 5.0, 10080.0)


def news_max_per_poll():
    try:
        return max(1, min(10, int(os.environ.get("DISPATCH_NEWS_MAX_PER_POLL") or 1)))
    except ValueError:
        return 1


def news_max_per_day():
    try:
        return max(1, min(50, int(os.environ.get("DISPATCH_NEWS_MAX_PER_DAY") or 3)))
    except ValueError:
        return 3


def news_timeout_seconds():
    return _bounded_float("DISPATCH_NEWS_TIMEOUT_SECONDS", 12.0, 3.0, 60.0)


def news_model():
    raw = (os.environ.get("DISPATCH_NEWS_MODEL") or model_name()).strip()
    return raw or model_name()


def news_interests():
    return (os.environ.get("DISPATCH_NEWS_INTERESTS") or "").strip()


def news_queries():
    raw = (os.environ.get("DISPATCH_NEWS_QUERIES") or "").strip()
    if not raw:
        return []
    return [" ".join(part.split()) for part in raw.split(";") if part.strip()]


def news_feeds():
    raw = (os.environ.get("DISPATCH_NEWS_FEEDS") or "").strip()
    if not raw:
        return []
    feeds = []
    for part in raw.split(","):
        url = part.strip()
        if not url:
            continue
        label = "feed"
        if "=" in url and not url.startswith(("http://", "https://")):
            label, url = url.split("=", 1)
            label = label.strip() or "feed"
        feeds.append((label, url.strip()))
    return feeds


def self_repo_path():
    raw = os.environ.get("DISPATCH_SELF_REPO", "").strip()
    if raw:
        return Path(raw).expanduser()
    return dispatch_home() / "projects" / "ahsan-clone"


def opencode_bin():
    env = os.environ.get("DISPATCH_OPENCODE_BIN")
    if env:
        return env
    cli_root = Path.home() / "Library" / "Application Support" / "ai.opencode.desktop" / "cli"
    candidates = []
    try:
        candidates.extend(sorted(
            (path / "opencode-cli" for path in cli_root.iterdir() if path.is_dir()),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        ))
    except OSError:
        pass
    for path in candidates:
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    found = shutil.which("opencode-cli")
    if found:
        return found
    return "opencode"


def approval_ttl_seconds():
    try:
        return int(os.environ.get("DISPATCH_APPROVAL_TTL", "1800"))
    except ValueError:
        return 1800


def outbound_flag():
    return os.environ.get("HARNESS_OUTBOUND_QUEUE", "0").strip().lower() not in ("0", "false", "no", "")


def chrome_bin():
    raw = os.environ.get("DISPATCH_CHROME_BIN", "").strip()
    if raw:
        return raw
    mac = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    if mac.is_file():
        return str(mac)
    for name in ("google-chrome", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    return ""

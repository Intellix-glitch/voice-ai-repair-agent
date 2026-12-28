"""Central configuration. Reads environment variables (and an optional .env file)."""
from __future__ import annotations

import os
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
RESULTS_DIR = ROOT / "results"
DOCS_DIR = ROOT / "docs"
SQL_DIR = ROOT / "sql"


def _load_dotenv() -> None:
    if os.getenv("DISABLE_DOTENV", "").strip().lower() in ("1", "true", "yes", "on"):
        return
    env_path = ROOT / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()


def database_url() -> str:
    url = os.getenv("DATABASE_URL")
    if url:
        if url.startswith("postgres://"):
            url = "postgresql+psycopg://" + url[len("postgres://"):]
        return url
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{(DATA_DIR / 'app.db').as_posix()}"


def mongo_uri() -> str:
    return os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017")


def mongo_db() -> str:
    return os.getenv("MONGO_DB", "voice_agent")


def mongo_mode() -> str:
    return os.getenv("MONGO_MODE", "auto").lower()


def mongo_fallback_path() -> Path:
    return Path(os.getenv("MONGO_FALLBACK_PATH", str(DATA_DIR / "mongo_fallback.json")))


def tomorrow_date() -> date:
    override = os.getenv("TOMORROW_DATE")
    if override:
        return date.fromisoformat(override)
    return date.today() + timedelta(days=1)


def outbound_max_attempts() -> int:
    """Max outbound call attempts per visit. Defaults to 3 on a bad or unset value."""
    raw = os.getenv("OUTBOUND_MAX_ATTEMPTS", "").strip()
    try:
        value = int(raw)
    except ValueError:
        return 3
    return value if value > 0 else 3


_PROVIDER_ALIASES = {
    "openai": "openai",
    "gpt": "openai",
    "google": "google_genai",
    "gemini": "google_genai",
    "google_genai": "google_genai",
    "google-genai": "google_genai",
    "groq": "groq",
}

_DEFAULT_MODELS = {
    "openai": "gpt-4o-mini",
    "google_genai": "gemini-2.5-flash",
    "groq": "llama-3.3-70b-versatile",
}


def _env_value(*names: str) -> str | None:
    for name in names:
        value = os.getenv(name)
        if value and value.strip():
            return value.strip()
    return None


def llm_provider() -> str:
    """Active LangChain provider: openai, google_genai or groq."""
    configured = os.getenv("LLM_PROVIDER", "").strip().lower()
    if configured:
        return _PROVIDER_ALIASES.get(configured, configured)
    if os.getenv("OPENAI_API_KEY"):
        return "openai"
    if _env_value("GOOGLE_API_KEY", "GEMINI_API_KEY"):
        return "google_genai"
    if os.getenv("GROQ_API_KEY"):
        return "groq"
    return "openai"


def llm_api_key(provider: str | None = None) -> str | None:
    provider = llm_provider() if provider is None else provider
    if provider == "openai":
        return _env_value("OPENAI_API_KEY")
    if provider == "google_genai":
        return _env_value("GOOGLE_API_KEY", "GEMINI_API_KEY")
    if provider == "groq":
        return _env_value("GROQ_API_KEY")
    return None


def llm_model(provider: str | None = None) -> str:
    configured = os.getenv("LLM_MODEL", "").strip()
    if configured:
        return configured
    provider = llm_provider() if provider is None else provider
    return _DEFAULT_MODELS.get(provider, "gpt-4o-mini")


def openai_api_key() -> str | None:
    """Kept for backward compatibility; use llm_api_key() for the active provider."""
    return _env_value("OPENAI_API_KEY")


def llm_enabled() -> bool:
    return bool(llm_api_key())


def llm_engine_name(provider: str | None = None) -> str:
    provider = llm_provider() if provider is None else provider
    return f"langchain_{provider}"


def langsmith_api_key() -> str | None:
    return _env_value("LANGSMITH_API_KEY", "LANGCHAIN_API_KEY")


def langsmith_project() -> str:
    return _env_value("LANGSMITH_PROJECT", "LANGCHAIN_PROJECT") or "voice-agent"


def configure_langsmith_env() -> bool:
    """Enable LangSmith tracing when a key exists. Safe to call more than once."""
    key = langsmith_api_key()
    if not key:
        return False
    project = langsmith_project()
    # Set both the current LANGSMITH_* names and the older LANGCHAIN_* aliases.
    os.environ["LANGSMITH_TRACING"] = "true"
    os.environ["LANGCHAIN_TRACING_V2"] = "true"
    os.environ["LANGSMITH_API_KEY"] = key
    os.environ["LANGCHAIN_API_KEY"] = key
    os.environ["LANGSMITH_PROJECT"] = project
    os.environ["LANGCHAIN_PROJECT"] = project
    # langsmith caches get_env_var(); clear it so late config changes take effect.
    try:
        from langsmith.utils import get_env_var

        get_env_var.cache_clear()
    except Exception:
        pass
    return True


# Apply LangSmith env at package-config load time, before LangChain/LangSmith import.
_LANGSMITH_READY = configure_langsmith_env()

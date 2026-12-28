"""Test configuration: DATABASE_URL when set, else isolated SQLite; JSON Mongo fallback; no LLM/LangSmith calls."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TEST_DB = ROOT / "data" / "test_app.db"
TEST_MONGO = ROOT / "data" / "test_mongo.json"

# Keep an exported DATABASE_URL (for example PostgreSQL); use isolated SQLite only when unset.
if not os.getenv("DATABASE_URL"):
    os.environ["DISABLE_DOTENV"] = "1"
os.environ["MONGO_MODE"] = "json"
os.environ["MONGO_FALLBACK_PATH"] = str(TEST_MONGO)
os.environ["TOMORROW_DATE"] = "2026-12-27"
for _name in (
    "OPENAI_API_KEY",
    "GOOGLE_API_KEY",
    "GEMINI_API_KEY",
    "GROQ_API_KEY",
    "LLM_PROVIDER",
    "LLM_MODEL",
    "LANGSMITH_API_KEY",
    "LANGCHAIN_API_KEY",
    "LANGSMITH_TRACING",
    "LANGCHAIN_TRACING_V2",
    "LANGSMITH_PROJECT",
    "LANGCHAIN_PROJECT",
    "TWILIO_ACCOUNT_SID",
    "TWILIO_AUTH_TOKEN",
    "TWILIO_FROM_NUMBER",
    "PUBLIC_BASE_URL",
    "TWILIO_VALIDATE_SIGNATURE",
    "OUTBOUND_MAX_ATTEMPTS",
):
    os.environ.pop(_name, None)


def pytest_sessionfinish(session, exitstatus):  # noqa: ARG001
    try:
        from src import db_postgres

        if db_postgres._engine is not None:
            db_postgres._engine.dispose()
    except Exception:
        pass
    for path in (TEST_DB, TEST_MONGO):
        try:
            path.unlink()
        except OSError:
            pass

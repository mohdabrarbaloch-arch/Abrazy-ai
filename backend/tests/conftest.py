"""Pytest configuration / shared fixtures."""
import os
import sys
from pathlib import Path

# Ensure backend/ is importable
BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

os.environ.setdefault("SECRET_KEY", "test-secret-key")
# A file database (not :memory:) so every connection in a test run sees the same tables.
import tempfile

_TEST_DB = Path(tempfile.mkdtemp(prefix="abrazy-test-")) / "test.db"
os.environ.setdefault("DATABASE_URL", f"sqlite+aiosqlite:///{_TEST_DB}")
os.environ.setdefault("RATE_LIMIT_PER_MINUTE", "100000")
os.environ.setdefault("LOGIN_ATTEMPTS_PER_MINUTE", "10")
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("LLM_PROVIDER", "ollama")


import asyncio  # noqa: E402

import pytest  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _tables():
    """Some unit tests touch the database without starting the app."""
    from app.core.db import init_db

    asyncio.run(init_db())

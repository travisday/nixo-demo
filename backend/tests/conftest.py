import sys
import os

# Ensure backend/ is on sys.path so imports work from tests/
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

# Set dummy env vars before any module-level clients are instantiated
os.environ.setdefault("OPENAI_API_KEY", "sk-test-dummy")
os.environ.setdefault("SLACK_BOT_TOKEN", "xoxb-test-dummy")
os.environ.setdefault("SLACK_APP_TOKEN", "xapp-test-dummy")

import pytest
import db as db_module


@pytest.fixture
async def in_memory_db():
    conn = await db_module.init_db(":memory:")
    yield conn
    await db_module.close_db()


@pytest.fixture
def sample_embedding() -> list[float]:
    return [0.1] * 1536

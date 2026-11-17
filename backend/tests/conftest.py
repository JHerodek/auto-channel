from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from autochannel.db.engine import create_engine


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 't.db'}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()

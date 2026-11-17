from sqlalchemy.ext.asyncio import AsyncEngine


async def test_pragmas_are_applied(engine: AsyncEngine) -> None:
    async with engine.connect() as conn:
        journal_mode = (await conn.exec_driver_sql("PRAGMA journal_mode")).scalar()
        foreign_keys = (await conn.exec_driver_sql("PRAGMA foreign_keys")).scalar()

    assert journal_mode == "wal"
    assert foreign_keys == 1

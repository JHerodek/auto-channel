"""Bloqueio otimista do rascunho da timeline: duas edições concorrentes não se sobrescrevem."""

import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from autochannel.db.base import Base, utcnow
from autochannel.db.models.timeline_draft import TimelineDraft


def test_second_concurrent_update_is_rejected(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'lock.db'}")
    Base.metadata.create_all(engine, tables=[TimelineDraft.__table__])  # type: ignore[list-item]
    now = utcnow()
    draft_id = uuid.uuid4()
    with Session(engine) as seed, seed.begin():
        seed.add(
            TimelineDraft(
                id=draft_id,
                project_id=uuid.uuid4(),
                production_id=uuid.uuid4(),
                variant="long_16x9",
                version=1,
                is_current=True,
                document={"clips": []},
                manual_edits={},
                created_at=now,
                updated_at=now,
            )
        )

    first, second = Session(engine), Session(engine)
    a, b = first.get(TimelineDraft, draft_id), second.get(TimelineDraft, draft_id)
    assert a is not None
    assert b is not None
    a.document = {"clips": ["a"]}
    first.commit()

    b.document = {"clips": ["b"]}
    with pytest.raises(StaleDataError):
        second.commit()
    second.rollback()

    with Session(engine) as check:
        stored = check.get(TimelineDraft, draft_id)
        assert stored is not None
        assert stored.document == {"clips": ["a"]}  # a edição da primeira não foi perdida
        assert stored.revision == 2
    first.close()
    second.close()

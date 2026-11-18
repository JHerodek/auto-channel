"""Checklist "Primeiro vídeo" (F1-T32): itens derivados do banco, sem nada duplicado."""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import exists, select

from autochannel.api.deps import SessionDep
from autochannel.db.models.approval import Approval
from autochannel.db.models.credential import Credential
from autochannel.db.models.idea import Idea
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project

router = APIRouter(prefix="/onboarding", tags=["onboarding"])

ChecklistKey = Literal[
    "gemini_key",
    "project_created",
    "idea_approved",
    "script_approved",
    "video_ready",
    "exported_or_scheduled",
]
ORDER: tuple[ChecklistKey, ...] = (
    "gemini_key",
    "project_created",
    "idea_approved",
    "script_approved",
    "video_ready",
    "exported_or_scheduled",
)
READY_STATUSES = ("REVIEW", "SCHEDULED", "PUBLISHING", "PUBLISHED", "EXPORTED")
DELIVERED_STATUSES = ("SCHEDULED", "PUBLISHING", "PUBLISHED", "EXPORTED")


class ChecklistItem(BaseModel):
    key: ChecklistKey
    done: bool


class ChecklistOut(BaseModel):
    items: list[ChecklistItem]
    done_count: int
    total: int
    next_key: ChecklistKey | None


async def _any(session: SessionDep, statement: object) -> bool:
    return bool(await session.scalar(select(exists(statement))))  # type: ignore[arg-type]


@router.get("/checklist", response_model=ChecklistOut)
async def get_checklist(session: SessionDep) -> ChecklistOut:
    done = {
        "gemini_key": await _any(
            session, select(Credential.id).where(Credential.provider == "gemini")
        ),
        "project_created": await _any(session, select(Project.id)),
        "idea_approved": await _any(
            session, select(Idea.id).where(Idea.status.in_(("approved", "used")))
        ),
        "script_approved": await _any(
            session, select(Approval.id).where(Approval.stage == "script")
        ),
        "video_ready": await _any(
            session, select(Production.id).where(Production.status.in_(READY_STATUSES))
        ),
        "exported_or_scheduled": await _any(
            session, select(Production.id).where(Production.status.in_(DELIVERED_STATUSES))
        ),
    }
    items = [ChecklistItem(key=key, done=done[key]) for key in ORDER]
    pending = [item.key for item in items if not item.done]
    return ChecklistOut(
        items=items,
        done_count=sum(1 for item in items if item.done),
        total=len(items),
        next_key=pending[0] if pending else None,
    )

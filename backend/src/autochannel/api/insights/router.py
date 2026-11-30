"""Insights de retenção por projeto (F4-T03): listar, gerar, aplicar ao prompt e desfazer."""

import uuid
from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.db.base import utcnow
from autochannel.db.models.strategy_report import StrategyReport
from autochannel.jobs.queue import enqueue
from autochannel.pipeline import insights as service

router = APIRouter(prefix="/projects/{project_id}/insights", tags=["insights"])


class InsightOutItem(BaseModel):
    index: int
    finding: str
    evidence: list[str]
    recommendation: str
    prompt_instruction: str


class ReportOut(BaseModel):
    id: uuid.UUID
    period: str
    created_at: str
    applied: bool
    applied_index: int | None
    discarded: int
    insights: list[InsightOutItem]


class ApplyIn(BaseModel):
    index: int = Field(ge=0, le=10)


class ApplyOut(BaseModel):
    template_version: int


def _report_out(report: StrategyReport) -> ReportOut:
    content: dict[str, Any] = report.content or {}
    applied = content.get("applied") or {}
    return ReportOut(
        id=report.id,
        period=report.period,
        created_at=report.created_at.isoformat(),
        applied=report.applied,
        applied_index=applied.get("index"),
        discarded=int(content.get("discarded", 0)),
        insights=[
            InsightOutItem(index=i, **item) for i, item in enumerate(content.get("insights", []))
        ],
    )


@router.get("", response_model=list[ReportOut])
async def list_insights(context: ProjectContextDep, session: SessionDep) -> list[ReportOut]:
    reports = await session.scalars(
        select(StrategyReport)
        .where(
            StrategyReport.project_id == context.project_id,
            StrategyReport.kind == service.REPORT_KIND,
        )
        .order_by(StrategyReport.created_at.desc())
        .limit(20)
    )
    return [_report_out(report) for report in reports]


@router.post("/actions/generate")
async def generate(context: ProjectContextDep, session: SessionDep) -> JSONResponse:
    job = await enqueue(
        session,
        "insights.generate",
        {"project_id": str(context.project_id)},
        now=utcnow(),
        project_id=context.project_id,
    )
    return JSONResponse(status_code=202, content={"job_id": str(job.id)})


@router.post("/{report_id}/actions/apply", response_model=ApplyOut)
async def apply(
    report_id: uuid.UUID, body: ApplyIn, context: ProjectContextDep, session: SessionDep
) -> ApplyOut:
    version = await service.apply_insight(session, context.project_id, report_id, body.index)
    return ApplyOut(template_version=version)


@router.post("/{report_id}/actions/revert", status_code=204)
async def revert(report_id: uuid.UUID, context: ProjectContextDep, session: SessionDep) -> None:
    await service.revert_insight(session, context.project_id, report_id)

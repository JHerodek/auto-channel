"""Conformidade da produção: relatório na hora e respostas do usuário (que criam nova versão)."""

import uuid
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.api.productions.common import get_production_or_404
from autochannel.audit.service import audit_request
from autochannel.db.base import utcnow
from autochannel.db.models.project import Project
from autochannel.db.models.seo_metadata import SeoMetadata
from autochannel.domain.compliance import ComplianceReport
from autochannel.domain.errors import DomainError
from autochannel.pipeline.compliance import compliance_report, latest_seo

router = APIRouter(prefix="/projects/{project_id}/productions/{production_id}", tags=["compliance"])


class ComplianceAnswers(BaseModel):
    synthetic_content: bool
    synthetic_reviewed: bool
    made_for_kids: bool
    kids_reviewed: bool


class ComplianceItemOut(BaseModel):
    code: str
    status: str
    message: str


class ComplianceOut(BaseModel):
    """Relatório de conformidade: bloqueado quando algum item está em `fail`."""

    blocking: bool
    items: list[ComplianceItemOut]


def report_out(report: ComplianceReport) -> dict[str, Any]:
    return {
        "blocking": report.blocking,
        "items": [
            {"code": item.code, "status": item.status.value, "message": item.message}
            for item in report.items
        ],
    }


@router.get("/compliance", response_model=ComplianceOut)
async def get_compliance(
    production_id: uuid.UUID, session: SessionDep, context: ProjectContextDep
) -> dict[str, Any]:
    production = await get_production_or_404(session, context.project_id, production_id)
    project = await session.get(Project, production.project_id)
    if project is None:
        raise DomainError(code="project.not_found", title="Projeto não encontrado", status=404)
    return report_out(await compliance_report(session, production, project))


@router.put("/compliance/answers")
async def put_answers(
    production_id: uuid.UUID,
    body: ComplianceAnswers,
    session: SessionDep,
    context: ProjectContextDep,
    request: Request,
) -> dict[str, Any]:
    await get_production_or_404(session, context.project_id, production_id)
    current = await latest_seo(session, production_id)
    if current is None:
        raise DomainError(
            code="seo.not_found",
            title="Gere os metadados antes de responder",
            status=409,
            detail="As respostas são guardadas nos metadados de publicação.",
        )
    now = utcnow()
    row = SeoMetadata(
        project_id=context.project_id,
        production_id=production_id,
        platform=current.platform,
        version=current.version + 1,
        title=current.title,
        description=current.description,
        tags=list(current.tags),
        hashtags=list(current.hashtags),
        category=current.category,
        language=current.language,
        made_for_kids=body.made_for_kids,
        synthetic_content=body.synthetic_content,
        affiliate_block=current.affiliate_block,
        extra={
            **(current.extra or {}),
            "synthetic_reviewed": body.synthetic_reviewed,
            "kids_reviewed": body.kids_reviewed,
        },
        created_at=now,
        updated_at=now,
    )
    session.add(row)
    await session.flush()
    await audit_request(
        session,
        request,
        action="compliance.answers",
        entity="production",
        entity_id=str(production_id),
        project_id=context.project_id,
        after=body.model_dump(),
    )
    return {"version": row.version, "answers": body.model_dump()}

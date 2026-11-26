"""Rotas de agentes (F6-T01a). Só existem no perfil `hybrid`; fora dele respondem 404."""

from fastapi import APIRouter, Depends

from autochannel.api.agents import finish, jobs, lease, manage
from autochannel.api.agents.deps import require_hybrid

router = APIRouter(dependencies=[Depends(require_hybrid)])
router.include_router(manage.router)
router.include_router(lease.router)
router.include_router(jobs.router)
router.include_router(finish.router)

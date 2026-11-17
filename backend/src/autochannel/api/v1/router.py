from fastapi import APIRouter

from autochannel.api.credentials import router as credentials
from autochannel.api.projects import router as projects
from autochannel.api.settings import router as settings
from autochannel.api.usage import router as usage
from autochannel.api.v1 import audit, events, me, session, system

api_v1 = APIRouter(prefix="/api/v1")
api_v1.include_router(session.router)
api_v1.include_router(system.router)
api_v1.include_router(projects.router)
api_v1.include_router(credentials.global_router)
api_v1.include_router(credentials.project_router)
api_v1.include_router(settings.global_router)
api_v1.include_router(settings.project_router)
api_v1.include_router(events.router)
api_v1.include_router(me.router)
api_v1.include_router(audit.router)
api_v1.include_router(usage.router)

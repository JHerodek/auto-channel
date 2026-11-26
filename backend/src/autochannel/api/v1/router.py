from fastapi import APIRouter, Depends

from autochannel.api import calendar
from autochannel.api import timeline as timeline_api
from autochannel.api.agents.complete import router as agents_complete
from autochannel.api.agents.jobs import router as agents_jobs
from autochannel.api.agents.lease import router as agents_lease
from autochannel.api.agents.router import router as agents
from autochannel.api.analytics import router as analytics
from autochannel.api.approvals import router as approvals
from autochannel.api.assets import router as assets
from autochannel.api.auth.guard import require_session
from autochannel.api.brand_kit import router as brand_kit
from autochannel.api.credentials import router as credentials
from autochannel.api.distribution import router as distribution
from autochannel.api.engagement import router as engagement
from autochannel.api.ideas import router as ideas
from autochannel.api.insights import router as insights
from autochannel.api.monetization import router as monetization
from autochannel.api.oauth import relay as oauth_relay
from autochannel.api.oauth import start as oauth_start
from autochannel.api.oauth import youtube as oauth_youtube
from autochannel.api.overview import router as overview
from autochannel.api.productions import bulk, history, media, storyboard
from autochannel.api.productions import compliance as compliance
from autochannel.api.productions import router as productions
from autochannel.api.projects import router as projects
from autochannel.api.render.callback import router as render_callback
from autochannel.api.revenue import dashboard as revenue_dashboard
from autochannel.api.revenue import imports as revenue_imports
from autochannel.api.revenue import router as revenue_entries
from autochannel.api.scenes import router as scenes
from autochannel.api.scripts import router as scripts
from autochannel.api.seo import router as seo
from autochannel.api.settings import router as settings
from autochannel.api.shorts import router as shorts
from autochannel.api.storage import router as storage
from autochannel.api.strategy import router as strategy
from autochannel.api.thumbnails import router as thumbnails
from autochannel.api.usage import router as usage
from autochannel.api.v1 import (
    audit,
    auth,
    backup,
    events,
    jobs,
    me,
    onboarding,
    render,
    session,
    system,
    voices,
)
from autochannel.api.voice_profiles import router as voice_profiles

api_v1 = APIRouter(prefix="/api/v1", dependencies=[Depends(require_session)])
api_v1.include_router(session.router)
api_v1.include_router(system.router)
api_v1.include_router(backup.router)
api_v1.include_router(voices.router)
api_v1.include_router(render.router)
api_v1.include_router(render_callback)
api_v1.include_router(projects.router)
api_v1.include_router(productions.router)
api_v1.include_router(ideas.router)
api_v1.include_router(scripts.router)
api_v1.include_router(approvals.router)
api_v1.include_router(distribution.router)
api_v1.include_router(distribution.publications_router)
api_v1.include_router(media.router)
api_v1.include_router(history.router)
api_v1.include_router(bulk.router)
api_v1.include_router(bulk.transitions_router)
api_v1.include_router(calendar.router)
api_v1.include_router(timeline_api.router)
api_v1.include_router(shorts.router)
api_v1.include_router(media.project_router)
api_v1.include_router(storage.router)
api_v1.include_router(assets.router)
api_v1.include_router(brand_kit.router)
api_v1.include_router(seo.router)
api_v1.include_router(storyboard.router)
api_v1.include_router(scenes.router)
api_v1.include_router(voice_profiles.router)
api_v1.include_router(compliance.router)
api_v1.include_router(engagement.router)
api_v1.include_router(agents)
api_v1.include_router(agents_lease)
api_v1.include_router(agents_jobs)
api_v1.include_router(agents_complete)
api_v1.include_router(analytics.router)
api_v1.include_router(insights.router)
api_v1.include_router(strategy.router)
api_v1.include_router(monetization.router)
api_v1.include_router(revenue_imports.router)
api_v1.include_router(revenue_entries.router)
api_v1.include_router(revenue_dashboard.router)
api_v1.include_router(overview.router)
api_v1.include_router(thumbnails.router)
api_v1.include_router(oauth_youtube.start_router)
api_v1.include_router(oauth_youtube.callback_router)
api_v1.include_router(oauth_start.router)  # depois do YouTube: `/{platform}` não o sombreia
api_v1.include_router(oauth_relay.router)
api_v1.include_router(credentials.global_router)
api_v1.include_router(credentials.project_router)
api_v1.include_router(settings.global_router)
api_v1.include_router(settings.project_router)
api_v1.include_router(events.router)
api_v1.include_router(me.router)
api_v1.include_router(onboarding.router)
api_v1.include_router(audit.router)
api_v1.include_router(auth.router)
api_v1.include_router(usage.router)
api_v1.include_router(jobs.router)

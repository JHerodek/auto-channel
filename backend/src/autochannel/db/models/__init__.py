"""Modelos registrados aqui para o Alembic enxergar as tabelas."""

from autochannel.db.models.analytics_snapshot import AnalyticsSnapshot
from autochannel.db.models.approval import Approval
from autochannel.db.models.asset import Asset
from autochannel.db.models.audio_master import AudioMaster
from autochannel.db.models.audit_log import AuditLog
from autochannel.db.models.brand_kit import BrandKit
from autochannel.db.models.budget import Budget
from autochannel.db.models.comment import Comment
from autochannel.db.models.comment_reply import CommentReply
from autochannel.db.models.credential import Credential
from autochannel.db.models.idea import Idea
from autochannel.db.models.job import Job
from autochannel.db.models.job_event import JobEvent
from autochannel.db.models.monetization_link import MonetizationLink
from autochannel.db.models.oauth_state import OAuthState
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.prompt_template import PromptTemplate
from autochannel.db.models.publication import Publication
from autochannel.db.models.rate_bucket import RateBucket
from autochannel.db.models.render import Render
from autochannel.db.models.render_agent import RenderAgent
from autochannel.db.models.render_segment import RenderSegment
from autochannel.db.models.revenue_entry import RevenueEntry
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.db.models.seo_metadata import SeoMetadata
from autochannel.db.models.series import Series
from autochannel.db.models.session import AuthSession
from autochannel.db.models.setting import Setting
from autochannel.db.models.social_account import SocialAccount
from autochannel.db.models.stock_search_cache import StockSearchCache
from autochannel.db.models.strategy_report import StrategyReport
from autochannel.db.models.thumbnail import Thumbnail, ThumbnailTemplate
from autochannel.db.models.timeline_draft import TimelineDraft
from autochannel.db.models.usage_record import UsageRecord
from autochannel.db.models.user import User
from autochannel.db.models.voice_profile import VoiceProfile
from autochannel.db.models.voiceover import Voiceover

__all__ = [
    "AnalyticsSnapshot",
    "Approval",
    "Asset",
    "AudioMaster",
    "AuditLog",
    "AuthSession",
    "BrandKit",
    "Budget",
    "Comment",
    "CommentReply",
    "Credential",
    "Idea",
    "Job",
    "JobEvent",
    "MonetizationLink",
    "OAuthState",
    "Production",
    "Project",
    "PromptTemplate",
    "Publication",
    "RateBucket",
    "Render",
    "RenderAgent",
    "RenderSegment",
    "RevenueEntry",
    "Scene",
    "Script",
    "SeoMetadata",
    "Series",
    "Setting",
    "SocialAccount",
    "StockSearchCache",
    "StrategyReport",
    "Thumbnail",
    "ThumbnailTemplate",
    "TimelineDraft",
    "UsageRecord",
    "User",
    "VoiceProfile",
    "Voiceover",
]

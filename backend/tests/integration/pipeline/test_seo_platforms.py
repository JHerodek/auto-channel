"""SEO por plataforma (F5-T02): Instagram corrige o limite na 2ª tentativa; seeds renderizam."""

import uuid
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker
from tests.integration.pipeline.test_seo import (
    _setup,
    engine,  # noqa: F401
)

from autochannel.db.models.seo_metadata import SeoMetadata
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import seo
from autochannel.providers.llm.fake import FakeLLMProvider
from autochannel.providers.llm.prompts.loader import load_seed_files
from autochannel.providers.llm.prompts.render import render
from autochannel.providers.llm.prompts.schemas import OUTPUT_SCHEMAS
from autochannel.providers.registry import ProviderRegistry


def _caption(text: str, hashtags: list[str] | None = None) -> dict[str, Any]:
    return {"caption": text, "hashtags": hashtags or ["#sono", "#rotina"]}


async def test_instagram_caption_too_long_is_corrected_on_the_second_attempt(
    engine: AsyncEngine,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    fake = FakeLLMProvider(
        [
            _caption("Dormir bem muda o dia. " * 100),  # > 2200 caracteres
            _caption("Dormir bem muda o dia: três hábitos simples para testar."),
        ]
    )

    async def fake_llm(self: ProviderRegistry, _project_id: uuid.UUID) -> FakeLLMProvider:
        return fake

    monkeypatch.setattr(ProviderRegistry, "llm", fake_llm)
    ctx = JobContext(uuid.uuid4(), "seo.generate", "test", factory, project_id=project_id)

    result = await seo.generate_seo(
        ctx, {"production_id": str(production_id), "platform": "instagram"}
    )

    assert result["platform"] == "instagram"
    assert len(fake.calls) == 2
    async with factory() as session:
        rows = list((await session.execute(select(SeoMetadata))).scalars())
    row = next(r for r in rows if r.platform == "instagram")
    assert row.version == 1
    assert row.title.startswith("Dormir bem muda")
    assert row.hashtags == ["#sono", "#rotina"]
    assert row.tags == []
    assert all(r.platform != "youtube" for r in rows)


def test_every_social_seed_renders_and_matches_its_schema() -> None:
    variables = {
        "language": "pt-BR",
        "project_name": "Canal",
        "niche": "Saúde",
        "script_summary": "Resumo.",
    }
    seeds = [s for s in load_seed_files() if s["kind"].startswith("seo_")]
    kinds = {s["kind"] for s in seeds}

    assert {"seo_youtube", "seo_tiktok", "seo_instagram", "seo_facebook", "seo_x"} <= kinds
    for seed in seeds:
        rendered = render(seed["user_template"], variables)
        system = render(seed["system_prompt"], variables)
        assert "{{" not in rendered, seed["kind"]
        assert "{{" not in system, seed["kind"]
        schema = OUTPUT_SCHEMAS[seed["output_schema"]["title"]]
        assert schema.model_json_schema()["title"] == seed["output_schema"]["title"]

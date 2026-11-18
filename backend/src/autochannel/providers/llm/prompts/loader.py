"""Carrega as seeds globais de prompts. Idempotente: rodar de novo não duplica versões."""

import json
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.models.prompt_template import PromptTemplate
from autochannel.providers.llm.prompts.schemas import OUTPUT_SCHEMAS

SEEDS_DIR = Path(__file__).parent / "seeds"


def load_seed_files(directory: Path = SEEDS_DIR) -> list[dict[str, Any]]:
    return [
        json.loads(path.read_text(encoding="utf-8")) for path in sorted(directory.glob("*.json"))
    ]


async def seed_prompts(session: AsyncSession, directory: Path = SEEDS_DIR) -> int:
    """Insere as versões de seed que ainda não existem. Devolve quantas linhas foram criadas."""
    inserted = 0
    for seed in load_seed_files(directory):
        schema_name = seed["output_schema"]["title"]
        exists = await session.scalar(
            select(PromptTemplate.id).where(
                PromptTemplate.scope_type == "global",
                PromptTemplate.scope_id.is_(None),
                PromptTemplate.kind == seed["kind"],
                PromptTemplate.name == seed["name"],
                PromptTemplate.version == seed["version"],
            )
        )
        if exists is not None:
            continue
        session.add(
            PromptTemplate(
                scope_type="global",
                scope_id=None,
                kind=seed["kind"],
                name=seed["name"],
                version=seed["version"],
                system_prompt=seed["system_prompt"],
                user_template=seed["user_template"],
                output_schema=OUTPUT_SCHEMAS[schema_name].model_json_schema(),
                variables=seed["variables"],
                is_active=True,
            )
        )
        inserted += 1
    await session.flush()
    return inserted

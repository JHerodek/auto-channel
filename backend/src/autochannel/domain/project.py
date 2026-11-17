"""Regras de Projeto (sem I/O): slug, nome e transições de arquivamento."""

import re
import unicodedata
from enum import StrEnum

from autochannel.domain.errors import DomainError

SLUG_PATTERN = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
SLUG_MIN_LENGTH = 3
SLUG_MAX_LENGTH = 40


class ProjectStatus(StrEnum):
    ACTIVE = "active"
    PAUSED = "paused"
    ARCHIVED = "archived"


def slugify(name: str) -> str:
    """`"Nutrição Mente"` → `"nutricao-mente"` (remove acentos e separa por hífen)."""
    decomposed = unicodedata.normalize("NFKD", name)
    ascii_only = decomposed.encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_only).strip("-")


def slug_from_name(name: str) -> str:
    """Slug de um nome: cortado em 40 caracteres (sem hífen sobrando) e com ao menos 3.

    `"Nutrição Mente"` → `"nutricao-mente"`. Nomes muito curtos ganham um sufixo.
    """
    slug = slugify(name)[:SLUG_MAX_LENGTH].strip("-")
    if len(slug) < SLUG_MIN_LENGTH:
        slug = f"{slug}-canal".strip("-")
    return slug


def numbered_slug(base: str, number: int) -> str:
    """`base` com sufixo `-2`, `-3`… sem passar do limite de tamanho."""
    suffix = f"-{number}"
    return f"{base[: SLUG_MAX_LENGTH - len(suffix)].rstrip('-')}{suffix}"


def validate_slug(slug: str) -> str:
    """Confere o formato do slug (3 a 40 caracteres, minúsculas, números e hífens)."""
    if not (SLUG_MIN_LENGTH <= len(slug) <= SLUG_MAX_LENGTH) or not SLUG_PATTERN.match(slug):
        raise DomainError(
            code="project.invalid_slug",
            title="Slug inválido",
            status=422,
            detail="Use de 3 a 40 letras minúsculas, números e hífens.",
        )
    return slug


def archive(status: ProjectStatus) -> ProjectStatus:
    if status is ProjectStatus.ARCHIVED:
        raise DomainError(
            code="project.invalid_transition",
            title="Projeto já está arquivado",
            status=409,
        )
    return ProjectStatus.ARCHIVED


def restore(status: ProjectStatus) -> ProjectStatus:
    if status is not ProjectStatus.ARCHIVED:
        raise DomainError(
            code="project.invalid_transition",
            title="Projeto não está arquivado",
            status=409,
        )
    return ProjectStatus.ACTIVE

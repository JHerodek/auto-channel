import pytest

from autochannel.domain.errors import DomainError
from autochannel.domain.project import (
    ProjectStatus,
    archive,
    restore,
    slugify,
    validate_slug,
)


@pytest.mark.parametrize(
    ("name", "slug"),
    [
        ("Nutrição Mente", "nutricao-mente"),
        ("NutriçãoMente", "nutricaomente"),
        ("  Canal -- Teste!  ", "canal-teste"),
    ],
)
def test_slugify_removes_accents_and_separators(name: str, slug: str) -> None:
    assert slugify(name) == slug


@pytest.mark.parametrize("slug", ["ab", "Ab-cd", "a--b", "-abc", "abc-", "x" * 41])
def test_validate_slug_rejects_invalid_formats(slug: str) -> None:
    with pytest.raises(DomainError) as info:
        validate_slug(slug)

    assert info.value.code == "project.invalid_slug"
    assert info.value.status == 422


def test_validate_slug_accepts_valid_slug() -> None:
    assert validate_slug("nutricao-mente") == "nutricao-mente"


def test_archive_twice_is_a_conflict() -> None:
    archived = archive(ProjectStatus.ACTIVE)

    with pytest.raises(DomainError) as info:
        archive(archived)

    assert info.value.status == 409
    assert info.value.code == "project.invalid_transition"


def test_restore_only_from_archived() -> None:
    assert restore(ProjectStatus.ARCHIVED) is ProjectStatus.ACTIVE
    with pytest.raises(DomainError) as info:
        restore(ProjectStatus.ACTIVE)
    assert info.value.status == 409

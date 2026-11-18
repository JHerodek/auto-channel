from autochannel.pipeline.ideation import is_duplicate, normalize_title, select_new_ideas
from autochannel.providers.llm.prompts.schemas import IdeaOut


def _idea(title: str) -> IdeaOut:
    return IdeaOut(title=title, angle="a", rationale="r", keywords=["k"], score=0.5)


def test_normalize_drops_accents_case_and_punctuation() -> None:
    assert normalize_title("Sono — 5 Hábitos!") == "sono 5 habitos"


def test_exact_and_near_duplicates_are_detected() -> None:
    assert is_duplicate("Sono profundo!", ["sono profundo"])
    assert is_duplicate("Hábitos para dormir melhor", ["Habitos para dormir melhor."])


def test_different_titles_are_kept() -> None:
    assert not is_duplicate("Chá para relaxar", ["5 hábitos para dormir"])


def test_repeated_title_inside_the_same_batch_is_discarded() -> None:
    accepted, discarded = select_new_ideas(
        [_idea("Título do vídeo um"), _idea("Título do vídeo um"), _idea("Outro assunto aqui")],
        existing=[],
    )
    assert [idea.title for idea in accepted] == ["Título do vídeo um", "Outro assunto aqui"]
    assert discarded == 1

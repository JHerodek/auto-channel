import pytest
from pydantic import ValidationError

from autochannel.providers.llm.prompts.schemas import IdeaBatch, IdeaOut

VALID_IDEA = {
    "title": "5 hábitos para dormir melhor",
    "angle": "Rotina noturna simples",
    "rationale": "Pergunta frequente do público",
    "keywords": ["sono", "rotina"],
    "score": 0.8,
}


def test_valid_batch_is_accepted() -> None:
    batch = IdeaBatch.model_validate({"ideas": [VALID_IDEA]})
    assert isinstance(batch.ideas[0], IdeaOut)


def test_score_above_one_is_rejected() -> None:
    with pytest.raises(ValidationError):
        IdeaBatch.model_validate({"ideas": [{**VALID_IDEA, "score": 1.5}]})


def test_too_many_ideas_is_rejected() -> None:
    with pytest.raises(ValidationError):
        IdeaBatch.model_validate({"ideas": [VALID_IDEA] * 21})

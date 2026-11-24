from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from autochannel.jobs.errors import PermanentError
from autochannel.providers.image.gemini_image import GeminiImageProvider


class _FakeModels:
    def __init__(self) -> None:
        self.calls = 0

    def generate_images(self, **kwargs: Any) -> Any:
        self.calls += 1
        image = SimpleNamespace(image_bytes=b"\x89PNG-fake")
        return SimpleNamespace(generated_images=[SimpleNamespace(image=image)])


class _FakeClient:
    def __init__(self) -> None:
        self.models = _FakeModels()


async def _refuse(cost: Decimal) -> None:
    raise PermanentError("budget.exceeded", "teto estourado")


async def _allow(cost: Decimal) -> None:
    return None


async def test_budget_refusal_happens_before_the_sdk_is_called(tmp_path: Path) -> None:
    client = _FakeClient()
    provider = GeminiImageProvider(
        "test-key-0000",
        "image-model-test",
        price_usd=Decimal("0.04"),
        before_call=_refuse,
        client_factory=lambda key: client,
    )

    with pytest.raises(PermanentError) as error:
        await provider.generate("Uma sala calma", width=1280, height=720, out_dir=tmp_path)

    assert error.value.code == "budget.exceeded"
    assert client.models.calls == 0


async def test_generated_image_is_written_to_disk(tmp_path: Path) -> None:
    client = _FakeClient()
    provider = GeminiImageProvider(
        "test-key-0000",
        "image-model-test",
        price_usd=Decimal("0.04"),
        before_call=_allow,
        client_factory=lambda key: client,
    )

    result = await provider.generate("Uma sala calma", width=1280, height=720, out_dir=tmp_path)

    assert result.path.read_bytes() == b"\x89PNG-fake"
    assert client.models.calls == 1
    assert result.provider == "gemini"

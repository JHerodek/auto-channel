from pathlib import Path

from PIL import Image

from autochannel.providers.image.fake import FakeImageGenProvider


async def test_fake_draws_an_image_of_the_requested_size(tmp_path: Path) -> None:
    result = await FakeImageGenProvider().generate(
        "Uma sala calma", width=1280, height=720, out_dir=tmp_path
    )

    assert result.path.exists()
    with Image.open(result.path) as image:
        assert image.size == (1280, 720)
    assert result.provider == "fake"

"""Escape do texto no ASS com o libass do `ffmpeg.lock`: texto malicioso sai literal no quadro.

Cada caso renderiza um quadro real (fundo preto, filtro `ass`) e mede a caixa dos pixels acesos.
Se o escape falhar, `\\N` quebra a linha (a caixa fica mais alta), `{\\b1}` some (vira tag e a
caixa fica estreita) e linhas `Dialogue:` injetadas viram eventos novos.
"""

from pathlib import Path

from PIL import Image

from autochannel.pipeline.render_segments import FONTS_DIR
from autochannel.render.captions import write_ass
from autochannel.render.ffmpeg.argcheck import escape_filter_path
from autochannel.render.ffmpeg.run import run_checked
from autochannel.render.overlays import OverlayCue
from autochannel.render.profile import RenderProfile

PROFILE = RenderProfile(width=640, height=360, fps=30)


async def _frame(tmp_path: Path, name: str, text: str) -> Image.Image:
    """Quadro de 0,5 s com `text` como `caption_top` (sem fade) sobre fundo preto, em tons de
    cinza binarizados (só o texto aceso)."""
    ass = tmp_path / f"{name}.ass"
    ass.write_text(
        write_ass([], PROFILE, overlays=[OverlayCue(0.0, 2.0, text, "caption_top", False, False)]),
        encoding="utf-8",
        newline="",  # o `\r` (se escapar) chega ao libass como está
    )
    out = tmp_path / f"{name}.png"
    graph = f"ass={escape_filter_path(str(ass))}:fontsdir={escape_filter_path(str(FONTS_DIR))}"
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:size=640x360:rate=30:duration=1",
            "-vf",
            graph,
            "-ss",
            "0.5",
            "-frames:v",
            "1",
            str(out),
        ],
        timeout_s=60,
    )
    with Image.open(out) as image:
        return image.convert("L").point(lambda value: 255 if value > 100 else 0)


async def _text_box(tmp_path: Path, name: str, text: str) -> tuple[int, int]:
    """(largura, altura) da caixa dos pixels acesos."""
    box = (await _frame(tmp_path, name, text)).getbbox()
    assert box is not None, f"nada desenhado para {text!r}"
    return box[2] - box[0], box[3] - box[1]


async def test_backslash_n_stays_on_one_line(tmp_path: Path) -> None:
    _, plain_height = await _text_box(tmp_path, "plain", "AAAA NBBBB")
    _, height = await _text_box(tmp_path, "escaped", "AAAA\\NBBBB")

    assert height < plain_height * 1.5  # uma linha só: `\N` não virou quebra


async def test_override_tags_are_drawn_as_text(tmp_path: Path) -> None:
    tag_width, _ = await _text_box(tmp_path, "tag", "{\\b1}X")
    x_width, _ = await _text_box(tmp_path, "x", "X")

    assert tag_width > x_width * 3  # chaves e "\b1" aparecem: não viraram negrito


async def test_carriage_return_cannot_inject_a_dialogue_line(tmp_path: Path) -> None:
    injected = "Dialogue: 1,0:00:00.00,0:00:09.00,OverlayTitle,,0,0,0,,INJETADO"
    text = f"A\r{injected}"

    ass = write_ass([], PROFILE, overlays=[OverlayCue(0.0, 2.0, text, "caption_top")])
    malicious = await _frame(tmp_path, "inject", text)
    reference = await _frame(tmp_path, "reference", f"A{injected}")

    assert "\r" not in ass
    assert sum(line.startswith("Dialogue:") for line in ass.splitlines()) == 1
    # o libass desenha exatamente o texto sem o controle: nenhum evento a mais no quadro
    assert malicious.tobytes() == reference.tobytes()

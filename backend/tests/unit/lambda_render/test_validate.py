import ast
from pathlib import Path
from typing import Literal

import argcheck
import pytest
import validate
from argcheck import ArgCheckError, fill_placeholders, validate_ffmpeg_args

from autochannel.render.ffmpeg.segment import build_segment_args
from autochannel.render.profile import RenderProfile
from autochannel.render.scene_spec import SceneSpec

NAMES = ["input0", "input1"]
PROFILE = RenderProfile(width=1280, height=720, fps=30, encoder="libx264")


def _scene(motion: Literal["fit", "ken_burns"] = "fit", zoom_total: int | None = None) -> SceneSpec:
    return SceneSpec(
        clip_sha256="a" * 64,
        clip_path=Path("{input0}"),  # o render remoto só recebe o placeholder
        in_s=0.0,
        motion=motion,
        frame_count=90,
        fps=30,
        clip_duration_s=5.0,
        zoom_total=zoom_total,
    )


# Argumentos gerados pelo mesmo construtor que o render remoto usa (F6-T01b, passo 3a).
ACCEPTED: dict[str, list[str]] = {
    "cena_com_legenda": build_segment_args(
        _scene(), PROFILE, "{output}", ass="{input1}", fonts_dir="{fonts}"
    ),
    "cena_sem_legenda": build_segment_args(_scene(), PROFILE, "{output}"),
    "ken_burns": build_segment_args(_scene(motion="ken_burns", zoom_total=90), PROFILE, "{output}"),
    "vertical_com_filter_complex": build_segment_args(
        _scene(), PROFILE, "{output}", vertical_mode="blur_bg"
    ),
    "vertical_com_legenda": build_segment_args(
        _scene(), PROFILE, "{output}", ass="{input1}", fonts_dir="{fonts}", vertical_mode="blur_bg"
    ),
    "filter_complex_manual": [
        "-i",
        "{input0}",
        "-filter_complex",
        "[0:v]scale=1080:-2[a];[a]crop=1080:1920[b]",
        "-map",
        "[b]",
        "{output}",
    ],
}

REJECTED: dict[str, list[str]] = {
    "url_remota_no_i": ["-i", "http://exemplo.invalid/x.mp4", "{output}"],
    "pipe_no_meio": ["-i", "{input0}", "pipe:1", "{output}"],
    "pipe_em_filtro": ["-i", "{input0}", "-vf", "movie=pipe:0", "{output}"],
    "file_em_filtro": ["-i", "{input0}", "-vf", "amovie=file:/etc/passwd", "{output}"],
    "filtro_lavfi": ["-i", "{input0}", "-vf", "lavfi=color", "{output}"],
    "lavfi_sem_opcoes": ["-i", "{input0}", "-vf", "lavfi", "{output}"],
    "filtro_movie": ["-i", "{input0}", "-vf", "movie=/etc/passwd", "{output}"],
    "movie_sem_opcoes": ["-i", "{input0}", "-vf", "movie", "{output}"],
    "ass_caminho_livre": ["-i", "{input0}", "-vf", "ass=/work/x.ass", "{output}"],
    "subtitles_caminho_livre": ["-i", "{input0}", "-vf", "subtitles=/tmp/x.ass", "{output}"],
    "fontsdir_livre": ["-i", "{input0}", "-vf", "ass={input1}:fontsdir=/etc", "{output}"],
    "textfile_proc": [
        "-i",
        "{input0}",
        "-vf",
        "drawtext=textfile=/proc/self/environ",
        "{output}",
    ],
    "fontfile_livre": [
        "-i",
        "{input0}",
        "-vf",
        "drawtext=fontfile=/etc/passwd:text=x",
        "{output}",
    ],
    "opcao_arquivo": ["-i", "{input0}", "-/vf", "/work/x", "{output}"],
    "filter_script_com_especificador": [
        "-i",
        "{input0}",
        "-filter_script:v",
        "{input1}",
        "{output}",
    ],
    "dump_attachment": ["-i", "{input0}", "-dump_attachment:t", "x", "{output}"],
    "attach_de_arquivo": ["-i", "{input0}", "-attach", "/etc/passwd", "{output}"],
    "formato_lavfi": ["-f", "lavfi", "-i", "{input0}", "{output}"],
    "formato_concat": ["-f", "concat", "-i", "{input0}", "{output}"],
    "safe_zero": ["-safe", "0", "-i", "{input0}", "{output}"],
    "saida_no_meio": ["-i", "{input0}", "{output}", "-an"],
    "placeholder_nao_declarado": ["-i", "{input9}", "{output}"],
    "sem_output": ["-i", "{input0}", "-an"],
}


@pytest.mark.parametrize("name", sorted(ACCEPTED))
def test_accepted_arguments(name: str) -> None:
    validate_ffmpeg_args(ACCEPTED[name], NAMES)


@pytest.mark.parametrize("name", sorted(REJECTED))
def test_rejected_arguments(name: str) -> None:
    with pytest.raises(ArgCheckError):
        validate_ffmpeg_args(REJECTED[name], NAMES)


def test_fill_escapes_windows_path_inside_filter() -> None:
    filled = fill_placeholders(
        ["-vf", "ass={input1}", "{output}"],
        {"input1": Path("C:\\x\\a.ass"), "output": Path("/work/out.mp4")},
    )
    assert filled == ["-vf", "ass=C\\\\:/x/a.ass", str(Path("/work/out.mp4"))]


def test_fill_keeps_input_and_output_raw() -> None:
    filled = fill_placeholders(
        ["-i", "{input0}", "{output}"],
        {"input0": Path("/work/in dir/a.mp4"), "output": Path("/work/o.mp4")},
    )
    assert filled == ["-i", str(Path("/work/in dir/a.mp4")), str(Path("/work/o.mp4"))]


def test_both_import_paths_expose_the_same_functions() -> None:
    assert validate.validate_ffmpeg_args is argcheck.validate_ffmpeg_args
    assert validate.fill_placeholders is argcheck.fill_placeholders


def test_input_name_outside_input_n_is_refused_even_unused() -> None:
    """Nome de insumo vira caminho na pasta de trabalho: `../x` não pode ser baixado."""
    with pytest.raises(ArgCheckError, match="nome de insumo inválido"):
        validate_ffmpeg_args(["-i", "{input0}", "{output}"], ["input0", "../x"])


def test_argcheck_imports_nothing_from_the_package() -> None:
    """A imagem Lambda leva só este arquivo: ele não pode importar `autochannel`."""
    tree = ast.parse(Path(argcheck.__file__).read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert "autochannel" not in imported

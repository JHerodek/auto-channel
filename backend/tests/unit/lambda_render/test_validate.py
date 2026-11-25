from pathlib import Path

import argcheck
import pytest
import validate
from argcheck import ArgCheckError, fill_placeholders, validate_ffmpeg_args

NAMES = ["input0", "input1"]

ACCEPTED: dict[str, list[str]] = {
    "cena_com_legenda": [
        "-i",
        "{input0}",
        "-vf",
        "scale=1080:1920,ass={input1}:fontsdir={fonts}",
        "-frames:v",
        "90",
        "{output}",
    ],
    "ken_burns": [
        "-i",
        "{input0}",
        "-vf",
        "zoompan=z='min(zoom+0.0015,1.12)':d=90,fps=30",
        "{output}",
    ],
    "vertical_filter_complex": [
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
    "filtro_lavfi": ["-i", "{input0}", "-vf", "lavfi=color", "{output}"],
    "filtro_movie": ["-i", "{input0}", "-vf", "movie=/etc/passwd", "{output}"],
    "ass_caminho_livre": ["-i", "{input0}", "-vf", "ass=/work/x.ass", "{output}"],
    "opcao_arquivo": ["-i", "{input0}", "-/vf", "/work/x", "{output}"],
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
    assert filled == ["-vf", "ass=C\\\\:/x/a.ass", "/work/out.mp4"]


def test_fill_keeps_input_and_output_raw() -> None:
    filled = fill_placeholders(
        ["-i", "{input0}", "{output}"],
        {"input0": Path("/work/in dir/a.mp4"), "output": Path("/work/o.mp4")},
    )
    assert filled == ["-i", "/work/in dir/a.mp4", "/work/o.mp4"]


def test_both_import_paths_expose_the_same_functions() -> None:
    assert validate.validate_ffmpeg_args is argcheck.validate_ffmpeg_args
    assert validate.fill_placeholders is argcheck.fill_placeholders


def test_input_name_outside_input_n_is_refused_even_unused() -> None:
    """Nome de insumo vira caminho na pasta de trabalho: `../x` não pode ser baixado."""
    with pytest.raises(ArgCheckError, match="nome de insumo inválido"):
        validate_ffmpeg_args(["-i", "{input0}", "{output}"], ["input0", "../x"])

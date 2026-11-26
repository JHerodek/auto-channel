"""Validação e preenchimento de argumentos do FFmpeg recebidos de fora (F6-T03a).

Este módulo não importa nada do pacote `autochannel`: a imagem Lambda copia este arquivo sozinho.
Os agentes e o Lambda só executam argumentos que passam por `validate_ffmpeg_args`.

A validação é por **lista de permitidos**: só as opções, os valores e os filtros que o render
remoto realmente gera entram. Lista de proibidos não serve, porque o FFmpeg tira aspas e barras
invertidas dos nomes antes de usá-los (`'movie'=…`, `mo\\vie=…`), e aceita muitas opções que
gravam ou leem arquivos (`-progress`, `stats_file=`, saídas extras).
"""

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Final

PLACEHOLDER_RE: Final = re.compile(r"\{([^{}]*)\}")
EXACT_PLACEHOLDER_RE: Final = re.compile(r"^\{([^{}]*)\}$")
INPUT_NAME_RE: Final = re.compile(r"^input\d+$")
INPUT_TOKEN_RE: Final = re.compile(r"^\{(input\d+)\}$")

# Opções que não recebem valor.
FLAG_OPTIONS: Final = frozenset({"-y", "-hide_banner", "-an"})
# Opções que recebem exatamente um valor. O valor é conferido pela regra da opção (ver abaixo).
VALUE_OPTIONS: Final = frozenset(
    {
        "-loglevel",
        "-i",
        "-frames",
        "-vf",
        "-filter_complex",
        "-c",
        "-crf",
        "-preset",
        "-profile",
        "-level",
        "-pix_fmt",
        "-r",
        "-fps_mode",
        "-loop",
        "-color_primaries",
        "-color_range",
        "-color_trc",
        "-colorspace",
        "-video_track_timescale",
        "-x264-params",
        "-stream_loop",
        "-map",
    }
)
# Filtros do grafo que o render remoto gera (scale/crop/pad de formato, legenda e zoom).
ALLOWED_FILTERS: Final = frozenset(
    {"scale", "crop", "pad", "fps", "setsar", "format", "ass", "zoompan", "setparams", "setpts",
     "null", "loop", "trim", "split", "overlay", "boxblur", "gblur"}
)  # fmt: skip
# Opção de filtro que aceita um caminho. Só vale com {inputN} (legenda) ou {fonts}.
PATH_KEYS: Final = frozenset({"ass", "subtitles", "fontsdir"})
SIMPLE_VALUE_RE: Final = re.compile(r"^[A-Za-z0-9_.:/=+,-]{1,96}$")
X264_PARAMS_RE: Final = re.compile(r"^[A-Za-z0-9_.:=,-]{1,256}$")
FORBIDDEN_CHARS_RE: Final = re.compile(r"['\"\\\x00-\x1f]")
# Expressão aritmética entre aspas simples, sem aspas, barras, dois-pontos nem colchetes.
QUOTED_EXPR_RE: Final = re.compile(r"'[A-Za-z0-9_.+\-*/(),<>!&|% ]*'")
REMOTE_SCHEME_RE: Final = re.compile(
    r"(?i)(?:^|[^a-z])(?:https?|ftp|tcp|udp|rtmp|file|pipe|concat|subfile|data):"
)


class ArgCheckError(ValueError):
    """Argumento recusado: o FFmpeg não roda com ele."""


def escape_filter_path(path: str) -> str:
    """Caminho dentro de um filtro `-vf`, com os dois níveis de escape do FFmpeg.

    Barras invertidas viram `/` (caminhos do Windows). Nível 1 (opção do filtro): `'`, `:` e `=`.
    Nível 2 (grafo): `\\`, `'`, `[`, `]`, `,` e `;`. Assim `:` vira `\\:` e `'` vira `\\\'`.
    """
    level1 = path.replace("\\", "/")
    for char in ("'", ":", "="):
        level1 = level1.replace(char, "\\" + char)
    return "".join("\\" + c if c in "\\'[],;" else c for c in level1)


def _check_placeholders(args: list[str], input_names: set[str]) -> None:
    for arg in args:
        for name in PLACEHOLDER_RE.findall(arg):
            if name == "output" or name == "fonts" or (name in input_names):
                continue
            raise ArgCheckError(f"placeholder não declarado: {{{name}}}")


def _check_graph(value: str, names: set[str]) -> None:
    """Grafo de filtro: só filtros permitidos, chaves simples e caminhos só com placeholders."""
    # Expressões entre aspas simples (ex.: zoompan do Ken Burns) só podem ter aritmética. Viram
    # um rótulo neutro antes da conferência; aspas em outros lugares (nome, chave) são recusadas.
    stripped = QUOTED_EXPR_RE.sub("Q", value)
    if FORBIDDEN_CHARS_RE.search(stripped):
        raise ArgCheckError("caractere não permitido no grafo de filtros")
    value = stripped
    if REMOTE_SCHEME_RE.search(value):
        raise ArgCheckError("esquema remoto ou especial não permitido")
    for node in re.split(r"[,;]", value):
        node = re.sub(r"^(?:\s*\[[^\]]*\])+", "", node).strip()
        node = re.sub(r"(?:\[[^\[\]]*\])+\s*$", "", node).strip()
        if not node:
            continue
        name_match = re.match(r"^([A-Za-z0-9_]+)(?:=(.*))?$", node)
        if name_match is None:
            raise ArgCheckError("nó de filtro malformado")
        name = name_match.group(1).lower()
        if name not in ALLOWED_FILTERS:
            raise ArgCheckError(f"filtro não permitido: {name}")
        options = name_match.group(2) or ""
        if name in ("ass", "subtitles"):
            # O primeiro valor do filtro é o arquivo da legenda: só pode ser um {inputN} declarado.
            first = options.split(":", 1)[0]
            exact = INPUT_TOKEN_RE.match(first)
            if exact is None or exact.group(1) not in names:
                raise ArgCheckError("ass/subtitles aceitam só um placeholder {inputN} declarado")
        for pair in options.split(":"):
            if not pair:
                continue
            key, _, val = pair.partition("=")
            key = key.lower()
            if key in PATH_KEYS:
                if key == "fontsdir":
                    if val != "{fonts}":
                        raise ArgCheckError("fontsdir só com {fonts}")
                else:
                    exact = INPUT_TOKEN_RE.match(val)
                    if exact is None or exact.group(1) not in names:
                        raise ArgCheckError("ass/subtitles só com {inputN} declarado")
            elif (
                ("{" in val or "}" in val)
                and val not in ("{fonts}", "{output}")
                and not INPUT_TOKEN_RE.match(val)
            ):
                # Placeholder de insumo fora de caminho não tem sentido num filtro.
                raise ArgCheckError("placeholder inesperado em opção de filtro")


def _check_value(option: str, value: str, names: set[str]) -> None:
    if option == "-i":
        exact = INPUT_TOKEN_RE.match(value)
        if exact is None or exact.group(1) not in names:
            raise ArgCheckError("-i precisa ser seguido de {inputN} declarado")
        return
    if option in ("-vf", "-filter_complex"):
        _check_graph(value, names)
        return
    if option == "-x264-params":
        if not X264_PARAMS_RE.match(value):
            raise ArgCheckError("valor de -x264-params fora do formato permitido")
        return
    if option == "-map":
        if not re.fullmatch(r"[[A-Za-z0-9_]{1,32}]", value):
            raise ArgCheckError("-map só aceita rótulo de grafo entre colchetes")
        return
    if option == "-stream_loop" and not re.fullmatch(r"-?[0-9]{1,3}", value):
        raise ArgCheckError("-stream_loop só aceita um número inteiro")
    if option == "-c" and value != "libx264":
        raise ArgCheckError("só o encoder libx264 é permitido no render remoto")
    if not SIMPLE_VALUE_RE.match(value):
        raise ArgCheckError(f"valor não permitido para {option}")


def validate_ffmpeg_args(args: list[str], input_names: list[str]) -> None:
    """Recusa tudo fora da lista de permitidos. Não executa nada."""
    for name in input_names:
        if not INPUT_NAME_RE.fullmatch(name):
            raise ArgCheckError(f"nome de insumo inválido: {name!r}")
    names = set(input_names)
    _check_placeholders(args, names)
    if not args or args[-1] != "{output}" or sum(a.count("{output}") for a in args) != 1:
        raise ArgCheckError("{output} precisa aparecer uma vez, como último argumento")

    index = 0
    last = len(args) - 1
    while index < last:
        token = args[index]
        if token in FLAG_OPTIONS:
            index += 1
            continue
        base, _, spec = token.partition(":")
        if spec and spec not in ("v", "a"):
            raise ArgCheckError(f"especificador de opção não permitido: {token}")
        if base not in VALUE_OPTIONS:
            raise ArgCheckError(f"argumento não permitido: {token}")
        if index + 1 >= last:
            raise ArgCheckError(f"opção sem valor: {token}")
        _check_value(base, args[index + 1], names)
        index += 2
    if index != last:
        raise ArgCheckError("argumento solto fora de opção permitida")


def fill_placeholders(args: list[str], paths: Mapping[str, Path]) -> list[str]:
    """Troca os placeholders por caminhos. Argumento inteiro (`-i`, saída): caminho cru.

    Dentro de filtro: caminho com `escape_filter_path`.
    """
    filled: list[str] = []
    for arg in args:
        exact = EXACT_PLACEHOLDER_RE.match(arg)
        if exact and exact.group(1) in paths:
            filled.append(str(paths[exact.group(1)]))
            continue

        def _replace(match: re.Match[str], _paths: Mapping[str, Path] = paths) -> str:
            name = match.group(1)
            if name not in _paths:
                raise ArgCheckError(f"placeholder sem caminho: {{{name}}}")
            return escape_filter_path(str(_paths[name]))

        filled.append(PLACEHOLDER_RE.sub(_replace, arg))
    return filled

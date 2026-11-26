"""Validação e preenchimento de argumentos do FFmpeg recebidos de fora (F6-T03a).

Este módulo não importa nada do pacote `autochannel`: a imagem Lambda copia este arquivo sozinho.
Os agentes e o Lambda só executam argumentos que passam por `validate_ffmpeg_args`.
"""

import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Final

PLACEHOLDER_RE: Final = re.compile(r"\{([^{}]*)\}")
EXACT_PLACEHOLDER_RE: Final = re.compile(r"^\{([^{}]*)\}$")
INPUT_NAME_RE: Final = re.compile(r"^input\d+$")
REMOTE_SCHEME_RE: Final = re.compile(
    r"(?i)(?:^|[^a-z])(?:https?|ftp|tcp|udp|rtmp|file|pipe|concat|subfile|data):"
)
# Opções (sem o especificador `:v`, `:t` etc.) que leem ou gravam fora dos insumos. `-f` é
# recusado por inteiro: o render remoto não escolhe formato (o `-f lavfi` do probe é local).
FORBIDDEN_OPTIONS: Final = frozenset(
    {
        "-filter_script",
        "-filter_complex_script",
        "-dump_attachment",
        "-attach",
        "-passlogfile",
        "-vstats_file",
        "-sdp_file",
        "-f",
        "-safe",
        "-protocol_whitelist",
        "-protocol_blacklist",
    }
)
FORBIDDEN_FILTERS: Final = frozenset(
    {"movie", "amovie", "sendcmd", "asendcmd", "zmq", "azmq", "lavfi"}
)
# Opções de filtro que leem um arquivo (ex.: `drawtext=textfile=/proc/self/environ`). Só valem
# com um placeholder de insumo ou de fontes logo depois do `=`.
FILE_OPTION_RE: Final = re.compile(
    r"(?:^|[=:,;\[\]])(?:textfile|fontfile|file|filename|dict|lutfile)=(?!\{(?:input\d+|fonts)\})",
    re.IGNORECASE,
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


def _filter_names(argument: str) -> Iterable[str]:
    """Nomes de filtro do grafo, de forma conservadora: cada trecho entre `,`, `;`, `[` e `]`."""
    for chunk in re.split(r"[,;\[\]]", argument):
        match = re.match(r"^\s*([A-Za-z0-9_]+)", chunk)
        if match:
            yield match.group(1).lower()


def _check_placeholders(args: list[str], input_names: set[str]) -> None:
    fixed = {"output", "fonts"}
    for arg in args:
        for name in PLACEHOLDER_RE.findall(arg):
            if name in fixed or (name in input_names and INPUT_NAME_RE.fullmatch(name)):
                continue
            raise ArgCheckError(f"placeholder não declarado: {{{name}}}")


def validate_ffmpeg_args(args: list[str], input_names: list[str]) -> None:
    """Recusa o que faria o FFmpeg ler fora dos insumos ou executar filtro perigoso."""
    # Todo insumo declarado vira arquivo com esse nome na pasta de trabalho: nome fora de `inputN`
    # (ex.: `../x`) é recusado mesmo sem placeholder que o use.
    for name in input_names:
        if not INPUT_NAME_RE.fullmatch(name):
            raise ArgCheckError(f"nome de insumo inválido: {name!r}")
    names = set(input_names)
    _check_placeholders(args, names)
    if not args or args[-1] != "{output}" or sum(a.count("{output}") for a in args) != 1:
        raise ArgCheckError("{output} precisa aparecer uma vez, como último argumento")
    for index, arg in enumerate(args):
        option = arg.split(":", 1)[0]  # `-filter_script:v` é a mesma opção que `-filter_script`
        if arg.startswith("-/") or option in FORBIDDEN_OPTIONS:
            raise ArgCheckError(f"opção não permitida: {arg}")
        if REMOTE_SCHEME_RE.search(arg):
            raise ArgCheckError(f"esquema remoto ou especial não permitido: {arg}")
        if arg == "-i":
            following = args[index + 1] if index + 1 < len(args) else ""
            match = EXACT_PLACEHOLDER_RE.match(following)
            if not match or match.group(1) not in names:
                raise ArgCheckError("-i precisa ser seguido de {inputN} declarado")
        # Todo argumento, não só os com `=`: `-vf movie` (sem opções) também carrega um filtro.
        _check_graph(arg, names)


def _check_graph(arg: str, names: set[str]) -> None:
    if any(name in FORBIDDEN_FILTERS for name in _filter_names(arg)):
        raise ArgCheckError("filtro não permitido no grafo")
    if FILE_OPTION_RE.search(arg):
        raise ArgCheckError("opção de arquivo só com {inputN} ou {fonts}")
    for match in re.finditer(r"(?:^|[,;\[\]:])(ass|subtitles)=", arg, re.IGNORECASE):
        exact_input = re.match(r"\{(input\d+)\}", arg[match.end() :])
        if exact_input is None or exact_input.group(1) not in names:
            raise ArgCheckError("ass/subtitles só com {inputN} declarado logo depois")
    for match in re.finditer(r"fontsdir=", arg):
        if not arg[match.end() :].startswith("{fonts}"):
            raise ArgCheckError("fontsdir só com {fonts}")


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

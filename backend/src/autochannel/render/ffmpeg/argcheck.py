"""Validação e preenchimento dos argumentos remotos do FFmpeg (F6-T01b / F6-T03a).

Sem imports do resto do pacote: a imagem do Lambda copia só este arquivo. O servidor monta os
argumentos com placeholders (`{input0}`, `{input1}`, `{fonts}`, `{output}`); quem executa checa
com `validate_ffmpeg_args` e só então troca os placeholders por caminhos com `fill_placeholders`.
"""

import re
from pathlib import Path

PLACEHOLDER_RE = re.compile(r"\{(input\d+|output|fonts)\}")
INPUT_RE = re.compile(r"^\{input(\d+)\}$")
BANNED_OPTIONS = frozenset(
    {"-filter_script", "-filter_complex_script", "-dump_attachment", "-lavfi"}
)
BANNED_SCHEME_RE = re.compile(
    r"(?:^|[\s=,;:\[])(?:http|https|ftp|tcp|udp|rtmp|file|pipe|concat|subfile|data):"
)
BANNED_FILTERS_RE = re.compile(
    r"(?:^|[,;\[=\s])(movie|amovie|sendcmd|asendcmd|zmq|azmq|lavfi)(?=[=,;\]\s]|$)"
)
FILTER_OPTIONS = frozenset({"-vf", "-filter_complex", "-af", "-lavfi"})
OUTPUT = "{output}"


class ArgumentRefusedError(ValueError):
    """Argumento recusado antes de qualquer execução."""


def _refuse(message: str) -> ArgumentRefusedError:
    return ArgumentRefusedError(message)


def _check_filter_value(value: str, input_names: set[str]) -> None:
    if BANNED_FILTERS_RE.search(value):
        raise _refuse("filtro não permitido")
    for match in re.finditer(r"(?:^|[,;\[])(ass|subtitles)=", value):
        if not re.match(r"\{input\d+\}", value[match.end() :]):
            raise _refuse("ass/subtitles só com um {inputN} logo depois")
    for match in re.finditer(r"fontsdir=", value):
        if not value[match.end() :].startswith("{fonts}"):
            raise _refuse("fontsdir só com {fonts}")
    for name in PLACEHOLDER_RE.findall(value):
        if name.startswith("input") and name not in input_names:
            raise _refuse(f"placeholder não declarado: {name}")


def validate_ffmpeg_args(args: list[str], input_names: list[str]) -> None:
    """Recusa qualquer coisa fora do contrato. Não executa nada."""
    names = set(input_names)
    if not args or args[-1] != OUTPUT or args.count(OUTPUT) != 1:
        raise _refuse("{output} precisa aparecer uma vez, como último argumento")
    previous = ""
    for index, arg in enumerate(args):
        if arg in BANNED_OPTIONS or arg.startswith("-/"):
            raise _refuse(f"opção não permitida: {arg}")
        if arg == "lavfi":
            raise _refuse("formato lavfi não permitido")
        lowered = arg.lower()
        if BANNED_SCHEME_RE.search(lowered):
            raise _refuse("endereço ou protocolo não permitido")
        if previous == "-i":
            match = INPUT_RE.match(arg)
            if match is None or f"input{match.group(1)}" not in names:
                raise _refuse("-i só aceita um {inputN} declarado")
        elif arg == "-i":
            pass
        elif index > 0 and args[index - 1] in FILTER_OPTIONS:
            _check_filter_value(arg, names)
        if arg != OUTPUT:
            for name in PLACEHOLDER_RE.findall(arg):
                if name.startswith("input") and name not in names:
                    raise _refuse(f"placeholder não declarado: {name}")
        if arg.count("{") != len(PLACEHOLDER_RE.findall(arg)):
            raise _refuse("placeholder desconhecido")
        if arg == OUTPUT and index != len(args) - 1:
            raise _refuse("{output} fora da última posição")
        previous = arg


def fill_placeholders(args: list[str], paths: dict[str, Path]) -> list[str]:
    """Troca placeholders por caminhos: cru no `-i` e na saída; escapado dentro de filtro."""
    filled: list[str] = []
    for index, arg in enumerate(args):
        if arg == OUTPUT:
            filled.append(str(paths["output"]))
            continue
        if index > 0 and args[index - 1] == "-i":
            name = INPUT_RE.match(arg)
            if name is None:
                raise _refuse("-i sem placeholder")
            filled.append(str(paths[f"input{name.group(1)}"]))
            continue

        def _replace(match: re.Match[str]) -> str:
            return escape_filter_path(str(paths[match.group(1)]))

        filled.append(PLACEHOLDER_RE.sub(_replace, arg))
    return filled


def escape_filter_path(path: str) -> str:
    r"""Caminho dentro de um filtro `-vf`, com os dois níveis de escape do FFmpeg.

    Barras invertidas viram `/` (caminhos do Windows). Nível 1 (opção do filtro): `'`, `:` e `=`.
    Nível 2 (grafo): `\`, `'`, `[`, `]`, `,` e `;`. Assim `:` vira `\:` e `'` vira `\\'`.
    """
    level1 = path.replace("\\", "/")
    for char in ("'", ":", "="):
        level1 = level1.replace(char, "\\" + char)
    return "".join("\\" + c if c in "\\'[],;" else c for c in level1)

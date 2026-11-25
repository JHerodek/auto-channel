"""Legendas ASS por segmento (ARQUITETURA §4.4, F1-T18).

Três funções puras: `ass_time` formata o tempo, `chunk_cues` agrupa palavras com tempo em cues e
`write_ass` gera o arquivo que o filtro `ass=` do FFmpeg queima no quadro. O chunker só vê as
palavras da cena, então uma frase nunca atravessa a fronteira entre cenas.
"""

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from autochannel.render.overlays import OverlayCue
from autochannel.render.profile import RenderProfile

# Versão do estilo entra no hash do segmento, junto com o estilo efetivo (cor e fonte do brand kit):
# mudar a receita da legenda sem mudar isto serviria cache antigo com a legenda antiga.
# 2 = estilo efetivo no hash (brand kit); segmentos em cache da versão 1 são refeitos uma vez.
CAPTION_STYLE_VERSION = 2

STRONG_PUNCTUATION = (".", "!", "?", "…")
SOFT_PUNCTUATION = (",", ";", ":")
ALL_PUNCTUATION = STRONG_PUNCTUATION + SOFT_PUNCTUATION


@dataclass(frozen=True)
class WordSpan:
    """Uma palavra com tempo local à cena (segundos)."""

    word: str
    start_s: float
    end_s: float


@dataclass(frozen=True)
class Cue:
    start_s: float
    end_s: float
    text: str  # linhas separadas por "\n"


@dataclass(frozen=True)
class CaptionStyle:
    font_name: str = "Inter"
    # Tamanho proporcional à altura do vídeo: 0,058 x 720 ≈ 42 pontos.
    font_ratio: float = 0.058
    primary_colour: str = "&H00FFFFFF"
    outline_colour: str = "&H00000000"
    back_colour: str = "&H80000000"
    outline: int = 3
    margin_v_at_720: int = 48


CAPTION_STYLE = CaptionStyle()

HEX_COLOR = re.compile(r"^#([0-9a-fA-F]{6})$")
# Nome de fonte vai numa linha ASS separada por vírgulas: só letras, dígitos, espaço, `-`, `_`, `.`.
FONT_NAME = re.compile(r"^[\w][\w .-]{0,63}$")


def ass_colour(hex_colour: object) -> str | None:
    """`#RRGGBB` vira `&H00BBGGRR` (ASS usa BGR e alfa 00 = opaco). Inválida: `None`."""
    match = HEX_COLOR.match(hex_colour.strip()) if isinstance(hex_colour, str) else None
    if match is None:
        return None
    rgb = match.group(1).upper()
    return f"&H00{rgb[4:6]}{rgb[2:4]}{rgb[0:2]}"


def caption_style_from_brand(
    colors: Mapping[str, Any] | None, fonts: Mapping[str, Any] | None
) -> CaptionStyle:
    """Estilo efetivo: cor do texto (`colors.text`) e fonte (`fonts.caption`) do brand kit.

    Valor ausente ou inválido cai no estilo padrão, campo a campo. Uma fonte bem formada mas que
    não está instalada passa: o libass troca por uma fonte padrão e o FFmpeg não falha.
    """
    style = CAPTION_STYLE
    colour = ass_colour((colors or {}).get("text", ""))
    if colour is not None:
        style = replace(style, primary_colour=colour)
    font = (fonts or {}).get("caption")
    if isinstance(font, str) and FONT_NAME.match(font.strip()):
        style = replace(style, font_name=font.strip())
    return style


def ass_time(seconds: float) -> str:
    """Tempo no formato ASS `H:MM:SS.cc` (centésimos arredondados para cima na metade)."""
    centis = max(0, math.floor(seconds * 100 + 0.5))
    hours, rest = divmod(centis, 360_000)
    minutes, rest = divmod(rest, 6_000)
    secs, cs = divmod(rest, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{cs:02d}"


def _is_punctuated(word: str, marks: tuple[str, ...]) -> bool:
    return word.endswith(marks)


def _wrap(words: Sequence[WordSpan], max_chars: int) -> list[str]:
    """Quebra greedy em linhas de até `max_chars`. Palavra maior que a linha fica sozinha."""
    lines: list[str] = []
    line = ""
    for item in words:
        if not line:
            line = item.word
        elif len(line) + 1 + len(item.word) <= max_chars:
            line = f"{line} {item.word}"
        else:
            lines.append(line)
            line = item.word
    if line:
        lines.append(line)
    return lines


def _fits(
    words: Sequence[WordSpan], *, max_chars: int, max_lines: int, max_duration_s: float
) -> bool:
    if not words:
        return True
    duration = words[-1].end_s - words[0].start_s
    if duration > max_duration_s:
        return False
    return len(_wrap(words, max_chars)) <= max_lines


def _break_before(current: list[WordSpan], groups: list[list[WordSpan]]) -> list[WordSpan]:
    """Fecha um grupo para caber a próxima palavra. Prefere a última pontuação; devolve o resto."""
    for index in range(len(current) - 2, -1, -1):
        if _is_punctuated(current[index].word, ALL_PUNCTUATION):
            groups.append(current[: index + 1])
            return current[index + 1 :]
    groups.append(current)
    return []


def chunk_cues(
    words: Sequence[WordSpan],
    *,
    max_chars: int = 42,
    max_lines: int = 2,
    max_duration_s: float = 3.5,
) -> list[Cue]:
    """Agrupa palavras em cues legíveis.

    Regras: fecha depois de ponto, exclamação ou interrogação; quando precisa quebrar por tamanho
    ou duração, volta à última pontuação do grupo; no fim, uma palavra curta sozinha entra na cue
    anterior se couber.
    """
    groups: list[list[WordSpan]] = []
    current: list[WordSpan] = []
    for item in words:
        while current and not _fits(
            [*current, item],
            max_chars=max_chars,
            max_lines=max_lines,
            max_duration_s=max_duration_s,
        ):
            current = _break_before(current, groups)
        current.append(item)
        if _is_punctuated(item.word, STRONG_PUNCTUATION):
            groups.append(current)
            current = []
    if current:
        groups.append(current)

    if len(groups) >= 2 and len(groups[-1]) == 1:
        last = groups[-1][0]
        if len(last.word.strip(".,;:!?…")) <= 4 and _fits(
            [*groups[-2], last],
            max_chars=max_chars,
            max_lines=max_lines,
            max_duration_s=max_duration_s,
        ):
            groups[-2] = [*groups[-2], last]
            groups.pop()

    return [
        Cue(
            start_s=group[0].start_s,
            end_s=group[-1].end_s,
            text="\n".join(_wrap(group, max_chars)),
        )
        for group in groups
    ]


# Caracteres de controle (C0, DEL e C1), menos o `\n`, que vira quebra de linha ASS. Um `\r` ou
# outro controle no meio do texto quebraria a linha `Dialogue:` ou viraria lixo no quadro.
_CONTROL_CHARS = re.compile(r"[\x00-\x09\x0b-\x1f\x7f-\x9f]")
# O libass não tem escape para a barra invertida: `\\N` ainda vira quebra de linha. Um *word
# joiner* (U+2060, invisível e sem largura) logo depois da barra impede que ela forme um comando
# (`\N`, `\n`, `\h`, `\{`) com o caractere seguinte; a barra continua visível.
_BACKSLASH_GUARD = "\\\u2060"


def _escape(text: str) -> str:
    """Texto do usuário como texto literal no evento ASS (sem tags, comandos nem linhas novas)."""
    clean = _CONTROL_CHARS.sub("", text)
    return (
        clean.replace("\\", _BACKSLASH_GUARD)
        .replace("{", "\\{")
        .replace("}", "\\}")
        .replace("\n", "\\N")
    )


OVERLAY_FADE_FRAMES = 8  # fade-in e fade-out de 8 quadros (F3-T12)
# preset -> (fração da altura, alinhamento ASS, negrito, faixa semitransparente)
OVERLAY_PRESETS: dict[str, tuple[float, int, int, bool]] = {
    "title": (0.07, 8, 1, False),  # centro-superior, negrito
    "lower_third": (0.05, 1, 0, True),  # canto inferior esquerdo, com faixa
    "caption_top": (0.05, 8, 0, False),  # centro-superior, discreto
}


def overlay_style_name(preset: str) -> str:
    return "Overlay" + "".join(part.capitalize() for part in preset.split("_"))


def write_ass(
    cues: Sequence[Cue],
    profile: RenderProfile,
    style: CaptionStyle = CAPTION_STYLE,
    overlays: Sequence[OverlayCue] = (),
) -> str:
    """Arquivo ASS com `PlayRes` igual à resolução do perfil e uma linha de evento por cue.

    Textos sobrepostos (`overlays`, F3-T12) usam estilos próprios e o mesmo arquivo do segmento.
    """
    font_size = round(profile.height * style.font_ratio)
    margin_v = round(profile.height * style.margin_v_at_720 / 720)
    header = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {profile.width}",
        f"PlayResY: {profile.height}",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, "
        "BorderStyle, Outline, Shadow, Alignment, MarginV",
        # BorderStyle 1 (contorno) é o padrão do libass: a legenda sai igual à de antes
        f"Style: Default,{style.font_name},{font_size},{style.primary_colour},"
        f"{style.outline_colour},{style.back_colour},1,1,{style.outline},0,2,{margin_v}",
    ]
    if overlays:
        header.extend(_overlay_style_lines(profile, style, margin_v))
    header.extend(
        [
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        ]
    )
    events = [
        f"Dialogue: 0,{ass_time(cue.start_s)},{ass_time(cue.end_s)},Default,,0,0,0,,"
        f"{_escape(cue.text)}"
        for cue in cues
    ]
    fade_ms = round(OVERLAY_FADE_FRAMES * 1000 / profile.fps)
    for overlay in overlays:
        events.append(
            f"Dialogue: 1,{ass_time(overlay.start_s)},{ass_time(overlay.end_s)},"
            f"{overlay_style_name(overlay.preset)},,0,0,0,,"
            f"{_fade_tag(overlay, fade_ms)}{_escape(overlay.text)}"
        )
    return "\n".join([*header, *events]) + "\n"


def _fade_tag(overlay: OverlayCue, fade_ms: int) -> str:
    """Fade só nas bordas reais do texto: o pedaço de um texto cortado na emenda entre clipes
    não pisca no meio (o `\\fad` de cada pedaço só entra onde o texto começa ou termina)."""
    fade_in = fade_ms if overlay.fade_in else 0
    fade_out = fade_ms if overlay.fade_out else 0
    if not fade_in and not fade_out:
        return ""
    return f"{{\\fad({fade_in},{fade_out})}}"


def _overlay_style_lines(profile: RenderProfile, style: CaptionStyle, margin_v: int) -> list[str]:
    """Estilos dos presets. `lower_third` usa caixa opaca (BorderStyle 3): no libass a caixa tem a
    cor do contorno, então o contorno recebe a cor semitransparente da faixa."""
    lines: list[str] = []
    for preset, (ratio, alignment, bold, box) in OVERLAY_PRESETS.items():
        size = round(profile.height * ratio)
        outline_colour = style.back_colour if box else style.outline_colour
        back = style.back_colour if box else "&H00000000"
        border_style = 3 if box else 1
        lines.append(
            f"Style: {overlay_style_name(preset)},{style.font_name},{size},"
            f"{style.primary_colour},{outline_colour},{back},{bold},{border_style},"
            f"{style.outline},0,{alignment},{margin_v}"
        )
    return lines

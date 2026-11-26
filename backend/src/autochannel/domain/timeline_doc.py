"""Documento editável da timeline (F3-T11a, passo 2): puro, sem I/O.

Trabalha na unidade de quadros (inteiros). Clipes são magnéticos: cada `start_frame` é o fim do
anterior. `validate_doc` levanta `DomainError("timeline.invalid")` com cada invariante quebrada.
"""

import copy
from typing import Any

from autochannel.domain.errors import DomainError

Doc = dict[str, Any]
VALID_TRANSITION_KINDS = frozenset({"fade", "fadeblack", "wipeleft", "slideleft", "dissolve"})
VALID_TEXT_PRESETS = frozenset({"title", "lower_third", "caption_top"})
MAX_TEXT_CHARS = 80  # o mesmo limite do `TextItem` do render


def _problem(errors: list[dict[str, str]], field: str, message: str) -> None:
    errors.append({"field": field, "message": message})


def validate_doc(doc: Doc) -> None:
    """Confere todas as invariantes e levanta um único erro com a lista completa."""
    errors: list[dict[str, str]] = []
    clips: list[Doc] = doc.get("clips", [])
    texts: list[Doc] = doc.get("texts", [])
    transitions: list[Doc] = doc.get("transitions", [])
    if doc.get("fps", 0) <= 0:
        _problem(errors, "fps", "fps deve ser positivo")
    expected_start = 0
    for index, clip in enumerate(clips):
        prefix = f"clips[{index}]"
        if clip["start_frame"] != expected_start:
            _problem(
                errors, f"{prefix}.start_frame", "clipes contíguos: começa onde o anterior termina"
            )
        if clip["frame_count"] < 1:
            _problem(errors, f"{prefix}.frame_count", "clipe com menos de 1 quadro")
        if clip["in_frame"] < 0:
            _problem(errors, f"{prefix}.in_frame", "ponto de entrada negativo")
        if clip.get("scene_offset", 0) < 0:
            _problem(errors, f"{prefix}.scene_offset", "posição na cena negativa")
        source = clip.get("source_frames")
        # Um clipe em loop (o render repete um vídeo mais curto que a cena) pode passar do fim da
        # fonte; o resto não. Quem recusa aparar além da fonte é esta checagem.
        if (
            source is not None
            and not clip.get("loop")
            and clip["in_frame"] + clip["frame_count"] > source
        ):
            _problem(errors, f"{prefix}.frame_count", "passa do fim do clipe fonte")
        if not 0 <= clip.get("volume", 1.0) <= 2:
            _problem(errors, f"{prefix}.volume", "volume entre 0 e 2")
        expected_start = clip["start_frame"] + clip["frame_count"]
    total = expected_start
    ids = [clip["id"] for clip in clips]
    for text in texts:
        if text["frame_count"] < 1 or text["start_frame"] < 0:
            _problem(errors, f"texts[{text['id']}]", "texto com duração ou início inválido")
        if text["start_frame"] + text["frame_count"] > total:
            _problem(errors, f"texts[{text['id']}]", "texto passa do fim da timeline")
        content = text.get("text")
        if not isinstance(content, str) or not content.strip():
            _problem(errors, f"texts[{text['id']}].text", "texto vazio")
        elif len(content) > MAX_TEXT_CHARS:
            _problem(errors, f"texts[{text['id']}].text", "texto com mais de 80 caracteres")
        if text.get("preset") not in VALID_TEXT_PRESETS:
            _problem(errors, f"texts[{text['id']}].preset", "preset de texto desconhecido")
    for transition in transitions:
        from_index = ids.index(transition["from_clip"]) if transition["from_clip"] in ids else -1
        neighbours = from_index >= 0 and from_index + 1 < len(clips)
        if not neighbours or clips[from_index + 1]["id"] != transition["to_clip"]:
            _problem(errors, f"transitions[{transition['id']}]", "transição só entre vizinhos")
            continue
        half = min(clips[from_index]["frame_count"], clips[from_index + 1]["frame_count"]) // 2
        if not 1 <= transition["frame_count"] <= half:
            _problem(
                errors, f"transitions[{transition['id']}]", "duração acima da metade do menor clipe"
            )
        if transition["frame_count"] % 2:
            # A junção divide a duração em duas metades iguais (F3-T13): só pares.
            _problem(errors, f"transitions[{transition['id']}]", "duração precisa ser par")
        if transition["kind"] not in VALID_TRANSITION_KINDS:
            _problem(
                errors, f"transitions[{transition['id']}].kind", "tipo de transição desconhecido"
            )
    if errors:
        raise DomainError(
            code="timeline.invalid",
            title="Timeline inválida",
            status=422,
            errors=errors,
        )


def total_frames(doc: Doc) -> int:
    clips: list[Doc] = doc.get("clips", [])
    return sum(clip["frame_count"] for clip in clips)


def clone(doc: Doc) -> Doc:
    return copy.deepcopy(doc)


def next_id(doc: Doc, prefix: str) -> str:
    """Próximo id livre `prefix<n>` (determinístico, para o desfazer ser reproduzível)."""
    used = {
        str(item["id"]) for key in ("clips", "texts", "transitions") for item in doc.get(key, [])
    }
    counter = 1
    while f"{prefix}{counter}" in used:
        counter += 1
    return f"{prefix}{counter}"


def reflow(doc: Doc) -> None:
    """Recalcula os `start_frame` de todos os clipes (modelo magnético), in place."""
    start = 0
    for clip in doc.get("clips", []):
        clip["start_frame"] = start
        start += clip["frame_count"]

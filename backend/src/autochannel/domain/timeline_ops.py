"""Operações do editor sobre o documento da timeline (F3-T11a, passo 3): puras, sem I/O.

`apply_op(doc, op) -> (novo_doc, inversa)`. A inversa é o delta para o documento anterior
(`{"op": "patch", "patch": ...}`, ver `timeline_patch`): desfazer restaura exatamente o estado de
antes (F3-T11b) guardando só o que mudou, não o documento inteiro. Históricos antigos ainda podem
ter `{"op": "restore", "doc": ...}` (snapshot), que continua aceito.
Toda operação termina com `validate_doc`; operação inválida levanta `DomainError`.
"""

from typing import Any

from autochannel.domain.errors import DomainError
from autochannel.domain.timeline_doc import Doc, clone, next_id, reflow, validate_doc
from autochannel.domain.timeline_patch import apply_patch, make_patch

Op = dict[str, Any]


def _invalid(code: str, title: str, field: str, message: str) -> DomainError:
    return DomainError(
        code=code, title=title, status=422, errors=[{"field": field, "message": message}]
    )


def _clip_index(doc: Doc, clip_id: str) -> int:
    for index, clip in enumerate(doc["clips"]):
        if clip["id"] == clip_id:
            return index
    raise _invalid("timeline.unknown_clip", "Clipe não encontrado", "clip", clip_id)


def _text_index(doc: Doc, item_id: str) -> int | None:
    """Índice do texto com esse id, ou `None` se o id não é de texto (F3-T17)."""
    for index, text in enumerate(doc.get("texts", [])):
        if text["id"] == item_id:
            return index
    return None


def _trim_text(doc: Doc, index: int, op: Op) -> None:
    """Texto é posicionado livremente: aparar não mexe nos outros itens (sem *reflow*)."""
    text = doc["texts"][index]
    delta = int(op["delta"])
    if op["edge"] == "end":
        text["frame_count"] += delta
    elif op["edge"] == "start":
        text["start_frame"] += delta
        text["frame_count"] -= delta
    else:
        raise _invalid("timeline.invalid_edge", "Borda inválida", "edge", str(op["edge"]))
    if text["frame_count"] < 1 or text["start_frame"] < 0:
        raise _invalid("timeline.trim_too_far", "Aparar demais", "delta", "o texto zeraria")


def _keep_scene_zoom(clip: Doc) -> None:
    """Fixa a base do zoom do Ken Burns na cena inteira antes de o clipe mudar de tamanho: o
    trecho continua o zoom da cena em vez de recomeçar (ADR-019)."""
    if not clip.get("zoom_frames"):
        clip["zoom_frames"] = int(clip.get("scene_frames") or clip["frame_count"])


def _trim(doc: Doc, op: Op) -> None:
    text_index = _text_index(doc, op["clip"])
    if text_index is not None:
        _trim_text(doc, text_index, op)
        return
    index = _clip_index(doc, op["clip"])
    clip = doc["clips"][index]
    delta = int(op["delta"])
    _keep_scene_zoom(clip)
    if op["edge"] == "end":
        clip["frame_count"] += delta
    elif op["edge"] == "start":
        # o início aparado sai da fonte e da cena: legendas e narração andam junto (ADR-019)
        clip["in_frame"] += delta
        clip["scene_offset"] = int(clip.get("scene_offset", 0)) + delta
        clip["frame_count"] -= delta
    else:
        raise _invalid("timeline.invalid_edge", "Borda inválida", "edge", str(op["edge"]))
    if clip["frame_count"] < 1 or clip["in_frame"] < 0 or clip.get("scene_offset", 0) < 0:
        raise _invalid("timeline.trim_too_far", "Aparar demais", "delta", "o clipe zeraria")
    reflow(doc)


def _split(doc: Doc, op: Op) -> None:
    index = _clip_index(doc, op["clip"])
    clip = doc["clips"][index]
    at = int(op["at_frame"])
    offset = at - clip["start_frame"]
    if not 0 < offset < clip["frame_count"]:
        raise _invalid("timeline.split_outside", "Divisão fora do clipe", "at_frame", str(at))
    if any(t["from_clip"] == clip["id"] or t["to_clip"] == clip["id"] for t in doc["transitions"]):
        raise _invalid(
            "timeline.transition_attached",
            "Remova a transição antes de dividir",
            "clip",
            clip["id"],
        )
    _keep_scene_zoom(clip)
    second = dict(clip)
    second["id"] = next_id(doc, "c")
    second["in_frame"] = clip["in_frame"] + offset
    # a 2ª metade continua a cena: legendas e narração seguem dali, não do começo (ADR-019)
    second["scene_offset"] = int(clip.get("scene_offset", 0)) + offset
    second["frame_count"] = clip["frame_count"] - offset
    clip["frame_count"] = offset
    doc["clips"].insert(index + 1, second)
    reflow(doc)


def _move(doc: Doc, op: Op) -> None:
    text_index = _text_index(doc, op["clip"])
    if text_index is not None:  # texto: posição livre em quadros, sem *reflow*
        target_frame = int(op["to_frame"])
        if target_frame < 0:
            raise _invalid(
                "timeline.invalid_frame", "Posição inválida", "to_frame", str(target_frame)
            )
        doc["texts"][text_index]["start_frame"] = target_frame
        return
    index = _clip_index(doc, op["clip"])
    target = int(op["to_index"])
    if not 0 <= target < len(doc["clips"]):
        raise _invalid("timeline.invalid_index", "Posição inválida", "to_index", str(target))
    clip = doc["clips"].pop(index)
    doc["clips"].insert(target, clip)
    _check_transitions_survive_move(doc, clip["id"])
    reflow(doc)


def _check_transitions_survive_move(doc: Doc, moved: str) -> None:
    """Transição só existe entre vizinhos: um `move` que separa o par é recusado com o nome dos
    clipes, em vez do erro genérico da validação do documento."""
    order = [str(c["id"]) for c in doc["clips"]]
    for transition in doc["transitions"]:
        before, after = str(transition["from_clip"]), str(transition["to_clip"])
        if before in order and after in order and order.index(after) == order.index(before) + 1:
            continue
        if moved in (before, after):
            detail = (
                f"O clipe {moved} tem uma transição com o clipe "
                f"{after if moved == before else before}. Remova a transição antes de mover o "
                "clipe e crie-a de novo depois, se quiser."
            )
        else:
            detail = (
                f"Mover o clipe {moved} para essa posição separa a transição entre os clipes "
                f"{before} e {after}. Remova a transição antes de mover."
            )
        raise DomainError(
            code="timeline.move_breaks_transition",
            title="Remova a transição antes de mover",
            status=422,
            detail=detail,
            errors=[{"field": "clip", "message": detail}],
        )


def _delete(doc: Doc, op: Op) -> None:
    text_index = _text_index(doc, op["clip"])
    if text_index is not None:  # texto some sem fechar buraco: não é magnético
        doc["texts"].pop(text_index)
        return
    index = _clip_index(doc, op["clip"])
    clip = doc["clips"].pop(index)
    doc["transitions"] = [
        t for t in doc["transitions"] if clip["id"] not in (t["from_clip"], t["to_clip"])
    ]
    # ripple: o modelo é magnético, então o buraco sempre fecha
    reflow(doc)


def _add_text(doc: Doc, op: Op) -> None:
    doc["texts"].append(
        {
            "id": next_id(doc, "t"),
            "start_frame": int(op["start_frame"]),
            "frame_count": int(op["frame_count"]),
            "text": str(op["text"])[:80],
            "preset": str(op["preset"]),
        }
    )


def _edit_text(doc: Doc, op: Op) -> None:
    """Troca o conteúdo e/ou o preset de um texto, no lugar (mesmo id, posição e duração).

    Diferente de excluir + `add_text`, é uma operação só: um desfazer, e o *rebase* reaplica
    sobre o mesmo texto. Texto vazio, maior que 80 caracteres ou preset desconhecido: 422.
    """
    item_id = str(op["id"])
    index = _text_index(doc, item_id)
    if index is None:
        raise _invalid("timeline.unknown_text", "Texto não encontrado", "id", item_id)
    if "text" not in op and "preset" not in op:
        raise _invalid("timeline.invalid_op", "Operação inválida", "op", "edit_text sem mudança")
    text = doc["texts"][index]
    if "text" in op:
        if not isinstance(op["text"], str):
            raise TypeError("text precisa ser string")
        text["text"] = op["text"]
    if "preset" in op:
        text["preset"] = str(op["preset"])


def _set_transition(doc: Doc, op: Op) -> None:
    doc["transitions"] = [
        t
        for t in doc["transitions"]
        if not (t["from_clip"] == op["from_clip"] and t["to_clip"] == op["to_clip"])
    ]
    if op["kind"] == "none":
        return
    doc["transitions"].append(
        {
            "id": next_id(doc, "x"),
            "from_clip": op["from_clip"],
            "to_clip": op["to_clip"],
            "kind": op["kind"],
            "frame_count": int(op["frame_count"]),
        }
    )


def _set_volume(doc: Doc, op: Op) -> None:
    clip = doc["clips"][_clip_index(doc, op["clip"])]
    volume = float(op["volume"])
    if not 0 <= volume <= 2:
        raise _invalid("timeline.invalid_volume", "Volume fora de 0 a 2", "volume", str(volume))
    clip["volume"] = volume


AUDIO_FIELDS: dict[str, tuple[float, float]] = {
    "music_volume": (0.0, 1.0),
    "duck_threshold": (0.01, 0.5),
    "duck_ratio": (1.0, 20.0),
    "fade_in_frames": (0.0, 600.0),
    "fade_out_frames": (0.0, 600.0),
}


def _set_audio(doc: Doc, op: Op) -> None:
    """Ajusta o áudio mestre: volume da trilha, ducking e fades (F3-T19, passo 1).

    Só campos conhecidos e dentro do limite; o que não vier no op fica como estava.
    """
    audio = doc.setdefault("audio", {})
    for field, value in op.items():
        if field == "op":
            continue
        if field not in AUDIO_FIELDS:
            raise _invalid(
                "timeline.unknown_audio_field", "Campo de áudio desconhecido", "field", field
            )
        low, high = AUDIO_FIELDS[field]
        number = float(value)
        if not low <= number <= high:
            raise _invalid(
                "timeline.audio_out_of_range", "Valor de áudio fora do limite", field, str(value)
            )
        audio[field] = int(number) if field.endswith("_frames") else number


CLIENT_OPS = frozenset(
    {
        "set_audio",
        "trim",
        "split",
        "move",
        "delete",
        "add_text",
        "edit_text",
        "set_transition",
        "set_volume",
    }
)

HANDLERS = {
    "set_audio": _set_audio,
    "trim": _trim,
    "split": _split,
    "move": _move,
    "delete": _delete,
    "add_text": _add_text,
    "edit_text": _edit_text,
    "set_transition": _set_transition,
    "set_volume": _set_volume,
}


def apply_op(doc: Doc, op: Op) -> tuple[Doc, Op]:
    name = str(op.get("op", ""))
    if name in ("patch", "restore"):  # usados pelo desfazer: só o servidor os gera
        target = clone(op["doc"]) if name == "restore" else apply_patch(doc, op["patch"])
        return target, inverse_of(target, doc)
    handler = HANDLERS.get(name)
    if handler is None:
        raise _invalid("timeline.unknown_op", "Operação desconhecida", "op", name)
    updated = clone(doc)
    try:
        handler(updated, op)
    except (KeyError, ValueError, TypeError, OverflowError, AttributeError) as error:
        # operação malformada vinda do cliente: 422, nunca 500
        raise _invalid(
            "timeline.invalid_op", "Operação inválida", "op", f"{name}: parâmetros inválidos"
        ) from error
    validate_doc(updated)
    return updated, inverse_of(updated, doc)


def inverse_of(after: Doc, before: Doc) -> Op:
    """Operação que leva `after` de volta a `before`: só o delta, não o documento inteiro."""
    return {"op": "patch", "patch": make_patch(after, before)}

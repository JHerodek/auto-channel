"""*Rebase* das edições da timeline quando o roteiro ou a narração são regenerados (F3-T20).

Puro, sem I/O. Duas partes:
- `match_scenes`: liga cenas antigas às novas (hash igual, senão posição e narração parecida);
- `rebase`: reaplica o registro de operações sobre o documento novo, ligando cada operação à
  cena que ela tocava. O que não cabe vira `conflicts` com um código, nunca some em silêncio.
"""

from difflib import SequenceMatcher
from typing import Any

from autochannel.domain.errors import DomainError
from autochannel.domain.timeline_doc import Doc, clone
from autochannel.domain.timeline_ops import apply_op

SIMILARITY = 0.7  # narração parecida o bastante para dizer que é "a mesma cena reescrita"


# Cena com `id`, `content_hash`, `narration_text`, `position` e `locked` (opcional; F3-T03).
SceneInfo = dict[str, Any]


def _similar(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


def match_scenes(old: list[SceneInfo], new: list[SceneInfo]) -> dict[str, str | None]:
    """Mapa `id antigo -> id novo` (ou `None` se a cena saiu do roteiro).

    1. mesmo `content_hash`: é a mesma cena, intacta;
    2. mesma posição e narração parecida (> 0,7): cena reescrita no lugar;
    3. narração parecida em qualquer posição: cena movida e reescrita.
    Cada cena nova serve no máximo a uma antiga. Cena travada (`locked`, F3-T03) nunca é
    substituída: só casa com a mesma cena intacta (passo 1); reescrita, fica sem par e as edições
    dela viram conflito `scene_locked_changed` no `rebase`.
    """
    mapping: dict[str, str | None] = {str(scene["id"]): None for scene in old}
    used: set[str] = set()

    by_hash: dict[str, str] = {}
    for scene in new:
        by_hash.setdefault(str(scene["content_hash"]), str(scene["id"]))
    for scene in old:
        target = by_hash.get(str(scene["content_hash"]))
        if target is not None and target not in used:
            mapping[str(scene["id"])] = target
            used.add(target)

    for scene in old:
        if mapping[str(scene["id"])] is not None or scene.get("locked"):
            continue
        same_slot = [
            n for n in new if n["position"] == scene["position"] and str(n["id"]) not in used
        ]
        for candidate in same_slot:
            if (
                _similar(str(scene["narration_text"]), str(candidate["narration_text"]))
                > SIMILARITY
            ):
                mapping[str(scene["id"])] = str(candidate["id"])
                used.add(str(candidate["id"]))
                break

    for scene in old:
        if mapping[str(scene["id"])] is not None or scene.get("locked"):
            continue
        best: tuple[float, str] | None = None
        for candidate in new:
            if str(candidate["id"]) in used:
                continue
            score = _similar(str(scene["narration_text"]), str(candidate["narration_text"]))
            if score > SIMILARITY and (best is None or score > best[0]):
                best = (score, str(candidate["id"]))
        if best is not None:
            mapping[str(scene["id"])] = best[1]
            used.add(best[1])
    return mapping


def rebase(
    old_doc: Doc,
    log: list[dict[str, Any]],
    new_doc: Doc,
    mapping: dict[str, str | None],
    locked_scenes: frozenset[str] = frozenset(),
) -> tuple[Doc, list[dict[str, str]], list[dict[str, Any]]]:
    """Reaplica `log` (operações em ordem) sobre `new_doc`.

    Devolve (documento, conflitos, operações aplicadas já com os ids do documento novo). A lista
    de aplicadas é o que o próximo rebase vai reaplicar: ela não guarda ids do documento antigo.

    Operação sobre clipe cuja cena saiu: conflito `scene_removed`. Transição presa a clipe que
    não existe mais: `transition_orphan`. Aparo além do que o clipe novo comporta: `trim_clamped`
    (a operação é descartada, não aplicada pela metade). Outros erros de regra viram conflito
    com o código do erro. Edição numa cena travada (`locked_scenes`, ids antigos) que não voltou
    intacta: conflito `scene_locked_changed` com a cena, nunca reaplicada noutra cena nem
    descartada em silêncio.
    """
    scene_of_old_clip = {str(clip["id"]): str(clip["scene_id"]) for clip in old_doc["clips"]}
    new_clip_by_scene = {str(clip["scene_id"]): str(clip["id"]) for clip in new_doc["clips"]}
    current = clone(new_doc)
    conflicts: list[dict[str, str]] = []
    applied: list[dict[str, Any]] = []

    def new_clip_for(old_clip_id: str) -> str | None:
        old_scene = scene_of_old_clip.get(old_clip_id)
        if old_scene is None:
            return None
        new_scene = mapping.get(old_scene)
        if new_scene is None:
            return None
        return new_clip_by_scene.get(new_scene)

    for op in log:
        name = str(op.get("op", ""))
        rewritten = dict(op)
        if name == "set_transition":
            from_new = new_clip_for(str(op["from_clip"]))
            to_new = new_clip_for(str(op["to_clip"]))
            if from_new is None or to_new is None:
                conflicts.append({"code": "transition_orphan", "op": name})
                continue
            rewritten["from_clip"], rewritten["to_clip"] = from_new, to_new
        elif "clip" in op and (
            str(op["clip"]) in scene_of_old_clip or op.get("_scene") is not None
        ):
            # a cena da operação: a do clipe no documento antigo, ou a marcada quando o clipe já
            # foi apagado (ex.: um "excluir" anterior)
            old_scene = scene_of_old_clip.get(str(op["clip"]), op.get("_scene"))
            new_scene = mapping.get(str(old_scene)) if old_scene is not None else None
            target = new_clip_by_scene.get(new_scene) if new_scene is not None else None
            if target is None:
                if new_scene is None and name == "delete":
                    continue  # cena já saiu do roteiro: não há o que apagar
                if new_scene is None and str(old_scene) in locked_scenes:
                    conflicts.append(
                        {"code": "scene_locked_changed", "op": name, "scene": str(old_scene)}
                    )
                    continue
                removed = new_scene is None
                conflicts.append(
                    {"code": "scene_removed" if removed else "clip_missing", "op": name}
                )
                continue
            rewritten["clip"] = target
            rewritten["_scene"] = new_scene
        try:
            current, _ = apply_op(current, rewritten)
        except DomainError as error:
            code = "trim_clamped" if name == "trim" else error.code
            conflict: dict[str, Any] = {"code": code, "op": name}
            if name == "trim":
                # dados para "Aplicar mesmo assim": o aparo é refeito até o limite do clipe novo
                conflict.update(
                    {
                        "clip": rewritten["clip"],
                        "edge": rewritten["edge"],
                        "delta": str(rewritten["delta"]),
                    }
                )
            conflicts.append(conflict)
            continue
        applied.append(rewritten)
    return current, conflicts, applied

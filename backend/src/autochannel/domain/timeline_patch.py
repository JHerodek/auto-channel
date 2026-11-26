"""Delta entre dois documentos da timeline (F3-T11b): o desfazer guarda só o que mudou. Puro.

`make_patch(src, dst)` devolve um patch JSON que leva `src` a `dst`; `apply_patch(src, patch)`
o aplica sem alterar `src`. O patch é exato (mesmos valores, mesma ordem) e pequeno: aparar um
clipe guarda o `frame_count` dele e os `start_frame` que o *reflow* mexeu, não o documento todo.

Formato (listas, para caber em JSON):
- `["=", valor]`: troca o valor inteiro;
- `["d", {chave: patch}, [chaves removidas]]`: dicionário, chave a chave;
- `["k", [ids na ordem] | None, {id: patch}]`: lista de itens com `id` único (clipes, textos,
  transições), casados pelo id; `None` = mesma ordem; item novo vem como `["=", item]`;
- `["l", {"índice": patch}]`: outra lista do mesmo tamanho, índice a índice.
"""

import copy
from typing import Any

Patch = list[Any]


def _ids(items: list[Any]) -> list[str] | None:
    """Ids dos itens, se todos são dicionários com `id` único; senão `None`."""
    if not all(isinstance(item, dict) and "id" in item for item in items):
        return None
    ids = [str(item["id"]) for item in items]
    return ids if len(set(ids)) == len(ids) else None


def make_patch(src: Any, dst: Any) -> Patch | None:
    """Patch de `src` para `dst`; `None` se são iguais."""
    if type(src) is type(dst) and src == dst:
        return None
    if isinstance(src, dict) and isinstance(dst, dict):
        changes: dict[str, Patch] = {}
        for key, value in dst.items():
            if key not in src:
                changes[key] = ["=", copy.deepcopy(value)]
                continue
            sub = make_patch(src[key], value)
            if sub is not None:
                changes[key] = sub
        removed = [key for key in src if key not in dst]
        return ["d", changes, removed]
    if isinstance(src, list) and isinstance(dst, list):
        src_ids, dst_ids = _ids(src), _ids(dst)
        if src_ids is not None and dst_ids is not None and (src or dst):
            by_id = dict(zip(src_ids, src, strict=True))
            items: dict[str, Patch] = {}
            for item_id, item in zip(dst_ids, dst, strict=True):
                if item_id not in by_id:
                    items[item_id] = ["=", copy.deepcopy(item)]
                    continue
                sub = make_patch(by_id[item_id], item)
                if sub is not None:
                    items[item_id] = sub
            # ordem igual (o caso comum: aparar, volume) não precisa ser guardada
            return ["k", None if dst_ids == src_ids else dst_ids, items]
        if len(src) == len(dst):
            positions: dict[str, Patch] = {}
            for index, (old, new) in enumerate(zip(src, dst, strict=True)):
                sub = make_patch(old, new)
                if sub is not None:
                    positions[str(index)] = sub
            return ["l", positions]
    return ["=", copy.deepcopy(dst)]


def apply_patch(src: Any, patch: Patch | None) -> Any:
    """Aplica o patch e devolve o valor novo (cópia nova dos trechos alterados)."""
    if patch is None:
        return copy.deepcopy(src)
    kind = patch[0]
    if kind == "=":
        return copy.deepcopy(patch[1])
    if kind == "d":
        changes, removed = patch[1], set(patch[2])
        out = {key: copy.deepcopy(value) for key, value in src.items() if key not in removed}
        for key, sub in changes.items():
            out[key] = apply_patch(src.get(key), sub)
        return out
    if kind == "k":
        ids = _ids(src) or []
        order, items = (ids if patch[1] is None else patch[1]), patch[2]
        by_id = dict(zip(ids, src, strict=True))
        return [apply_patch(by_id.get(item_id), items.get(item_id)) for item_id in order]
    if kind == "l":
        positions = patch[1]
        return [apply_patch(value, positions.get(str(index))) for index, value in enumerate(src)]
    raise ValueError(f"patch desconhecido: {kind}")

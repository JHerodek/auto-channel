"""Hash do segmento (ADR-004): só os insumos que mudam o quadro. Posição e índice ficam de fora.

Assim, mover, aparar ou inserir cenas antes não invalida o cache: o mesmo segmento serve de novo.
"""

import hashlib
import json
from typing import Any

from autochannel.render.profile import RenderProfile
from autochannel.render.scene_spec import SceneSpec


def sha256_json(data: Any) -> str:
    payload = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def segment_hash(scene: SceneSpec, profile: RenderProfile) -> str:
    return sha256_json(
        {
            "clip_asset_sha": scene.clip_sha256,
            "in_s": scene.in_s,
            "motion": scene.motion,
            "captions": [[c.start_s, c.end_s, c.text] for c in scene.captions],
            "frame_count": scene.frame_count,
            "transition_in": scene.transition_in.model_dump(mode="json")
            if scene.transition_in
            else None,
            "transition_out": scene.transition_out.model_dump(mode="json")
            if scene.transition_out
            else None,
            "profile": profile.hash(),
        }
    )

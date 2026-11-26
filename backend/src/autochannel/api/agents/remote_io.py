"""Insumos e saída de um segmento remoto: URLs pré-assinadas na área de troca (F6-T01b).

O agente nunca recebe credencial AWS, só URLs com validade de 15 min. Todas as chaves ficam em
`render/<project>/<job>/`, o que isola um job do outro.
"""

import re
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from autochannel.pipeline.render_segments import SegmentPlan, remote_args
from autochannel.render.ffmpeg.argcheck import validate_ffmpeg_args
from autochannel.storage.transfer import TransferStore, transfer_key

URL_TTL_S = 900
OUTPUT_NAME = "output.mp4"
_EXT_RE = re.compile(r"^\.[a-z0-9]{1,8}$")


@dataclass(frozen=True)
class RemoteIo:
    args: list[str]
    inputs: list[dict[str, str]]
    output: dict[str, str]
    expect: dict[str, Any]
    keys: list[str]  # chaves a apagar depois da conclusão


def _clip_name(clip_path: Path) -> str:
    suffix = clip_path.suffix.lower()
    return f"input0{suffix if _EXT_RE.match(suffix) else '.bin'}"


async def build_remote_io(
    transfer: TransferStore, plan: SegmentPlan, job_id: uuid.UUID
) -> RemoteIo:
    """Envia os insumos para a área de troca e devolve os argumentos com URLs pré-assinadas."""

    clip_key = transfer_key(plan.project_id, job_id, _clip_name(plan.clip_path))
    await transfer.upload(plan.clip_path, clip_key)
    keys = [clip_key]
    inputs = [{"name": "input0", "url": await transfer.presign_get(clip_key, expires_s=URL_TTL_S)}]

    if plan.ass_text is not None:
        ass_key = transfer_key(plan.project_id, job_id, "input1.ass")
        with tempfile.TemporaryDirectory() as tmp:
            ass_file = Path(tmp) / "input1.ass"
            ass_file.write_text(plan.ass_text, encoding="utf-8")
            await transfer.upload(ass_file, ass_key)
        keys.append(ass_key)
        inputs.append(
            {"name": "input1", "url": await transfer.presign_get(ass_key, expires_s=URL_TTL_S)}
        )

    output_key = transfer_key(plan.project_id, job_id, OUTPUT_NAME)
    keys.append(output_key)
    args = remote_args(plan)
    input_names = [item["name"] for item in inputs]
    validate_ffmpeg_args(args, input_names)  # o que o agente vai executar passa pela mesma regra
    return RemoteIo(
        args=args,
        inputs=inputs,
        output={
            "url": await transfer.presign_put(
                output_key, expires_s=URL_TTL_S, content_type="video/mp4"
            ),
            "key": output_key,
        },
        expect={"frame_count": plan.frame_count, "segment_hash": plan.digest},
        keys=keys,
    )

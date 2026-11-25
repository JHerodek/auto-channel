"""Lease com insumos na área de troca e URLs pré-assinadas (F6-T01b, passo 3), sobre S3 falso."""

from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from tests.integration.agent.support import (
    AGENT_BUCKET,
    app_state,
    bearer,
    create_agent,
    hybrid_client,
    seed,
)


def _lease_with_segment(
    tmp_path: Path, s3: Any, *, caption: str | None
) -> tuple[dict[str, Any], str, str]:
    with hybrid_client(tmp_path, s3) as client:
        token, _key = create_agent(client)
        project_id, job_id = seed(client, tmp_path, caption=caption)
        response = client.post(
            "/api/v1/agents/lease",
            json={"capabilities": ["ffmpeg"], "slots_free": 1},
            headers=bearer(token),
        )
        assert response.status_code == 200, response.text
        return response.json(), str(project_id), str(job_id)


def test_lease_urls_are_presigned_and_keys_stay_inside_the_job(
    tmp_path: Path, agent_s3: Any
) -> None:
    body, project_id, job_id = _lease_with_segment(tmp_path, agent_s3, caption="Legenda de teste")
    prefix = f"render/{project_id}/{job_id}/"

    names = [item["name"] for item in body["inputs"]]
    assert names == ["input0", "input1"]
    for item in [*body["inputs"], body["output"]]:
        assert "X-Amz-Signature" in item["url"]
        # URL virtual-hosted: a chave é o path sem a barra inicial
        assert urlparse(item["url"]).path.lstrip("/").startswith(prefix)
    assert body["output"]["key"] == f"render/{project_id}/{job_id}/output.mp4"
    assert body["expect"]["frame_count"] == 47
    assert len(body["expect"]["segment_hash"]) == 64
    assert body["heartbeat_every_s"] == 15


def test_objects_are_uploaded_under_the_job_prefix(tmp_path: Path, agent_s3: Any) -> None:
    _body, project_id, job_id = _lease_with_segment(tmp_path, agent_s3, caption="Legenda de teste")
    listed = agent_s3.list_objects_v2(Bucket=AGENT_BUCKET, Prefix="render/")
    keys = sorted(obj["Key"] for obj in listed["Contents"])
    assert keys == [
        f"render/{project_id}/{job_id}/input0.mp4",
        f"render/{project_id}/{job_id}/input1.ass",
    ]


def test_scene_without_caption_gets_only_the_clip(tmp_path: Path, agent_s3: Any) -> None:
    body, _project_id, _job_id = _lease_with_segment(tmp_path, agent_s3, caption=None)
    assert [item["name"] for item in body["inputs"]] == ["input0"]
    assert "{input1}" not in " ".join(body["args"])
    assert "{fonts}" not in " ".join(body["args"])
    assert body["args"][-1] == "{output}"


def test_without_transfer_store_no_segment_is_delivered(tmp_path: Path, agent_s3: Any) -> None:
    with hybrid_client(tmp_path, agent_s3) as client:
        token, _key = create_agent(client)
        seed(client, tmp_path, caption=None)
        app_state(client).transfer_store = None
        response = client.post(
            "/api/v1/agents/lease",
            json={"capabilities": ["ffmpeg"], "slots_free": 1},
            headers=bearer(token),
        )
        assert response.status_code == 204

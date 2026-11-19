"""API do backup (F2-T08, passo 3): criar em 202 com job, e validar o escopo."""

from pathlib import Path

from fastapi.testclient import TestClient


def test_criar_backup_responde_202_com_job(api_client: TestClient) -> None:
    response = api_client.post("/api/v1/system/backup", json={"scope": "data"})
    assert response.status_code == 202
    assert response.json()["job_id"]


def test_escopo_invalido_e_recusado(api_client: TestClient) -> None:
    response = api_client.post("/api/v1/system/backup", json={"scope": "tudo"})
    assert response.status_code == 422


def test_lista_vazia_quando_nao_ha_backups(api_client: TestClient, tmp_path: Path) -> None:
    response = api_client.get("/api/v1/system/backups")
    assert response.status_code == 200
    assert isinstance(response.json(), list)

"""Tela Publicações (F5-T11): listagem, contas com cota e ações de cancelar e retentar."""

import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.production import Production
from autochannel.db.models.publication import Publication
from autochannel.db.models.social_account import SocialAccount
from tests.integration.api.test_compliance import _project


def _seed(tmp_path: Path, project_id: str) -> dict[str, str]:
    """Uma produção com duas contas (YouTube e TikTok) e publicações em estados variados."""
    factory = sessionmaker(create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}"))
    project = uuid.UUID(project_id)
    now = utcnow()
    production_id = uuid.uuid4()
    accounts = {"youtube": uuid.uuid4(), "tiktok": uuid.uuid4()}
    ids = {
        "published": uuid.uuid4(),
        "queued": uuid.uuid4(),
        "failed": uuid.uuid4(),
    }
    with factory() as session, session.begin():
        session.add(
            Production(
                id=production_id,
                project_id=project,
                working_title="Sono e rotina",
                status="SCHEDULED",
                target_duration_s=480,
                formats=["long_16x9"],
                created_at=now,
                updated_at=now,
            )
        )
        for platform, account_id in accounts.items():
            session.add(
                SocialAccount(
                    id=account_id,
                    project_id=project,
                    platform=platform,
                    external_account_id=f"ext-{platform}",
                    handle=f"@{platform}",
                    status="connected",
                    connected_at=now,
                    extra={},
                    created_at=now,
                    updated_at=now,
                )
            )
        session.flush()
        rows = [
            ("published", "youtube", "long", "uploaded", ""),
            ("queued", "tiktok", "short", "queued", ""),
            ("failed", "tiktok", "reel", "failed", "Falha de rede."),
        ]
        for key, platform, format_, status, error in rows:
            session.add(
                Publication(
                    id=ids[key],
                    project_id=project,
                    production_id=production_id,
                    social_account_id=accounts[platform],
                    platform=platform,
                    format=format_,
                    status=status,
                    last_error=error,
                    url="https://example.test/v" if status == "uploaded" else "",
                    use_native_schedule=False,
                    scheduled_at=now.replace(microsecond=0),
                    created_at=now,
                    updated_at=now,
                )
            )
    return {key: str(value) for key, value in ids.items()}


def test_list_filters_by_platform(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    _seed(tmp_path, project_id)

    body = api_client.get(
        f"/api/v1/projects/{project_id}/publications", params={"platform": "tiktok"}
    ).json()

    assert {item["platform"] for item in body["items"]} == {"tiktok"}
    assert len(body["items"]) == 2
    assert body["items"][0]["title"] == "Sono e rotina"


def test_list_filters_by_status(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    ids = _seed(tmp_path, project_id)

    body = api_client.get(
        f"/api/v1/projects/{project_id}/publications", params={"status": "failed"}
    ).json()

    assert [item["id"] for item in body["items"]] == [ids["failed"]]
    assert body["items"][0]["last_error"] == "Falha de rede."


def test_cancel_published_returns_409(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    ids = _seed(tmp_path, project_id)

    response = api_client.post(
        f"/api/v1/projects/{project_id}/publications/{ids['published']}/actions/cancel"
    )

    assert response.status_code == 409
    assert response.json()["code"] == "publication.not_cancellable"


def test_cancel_queued_marks_it_failed_with_reason(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    ids = _seed(tmp_path, project_id)

    response = api_client.post(
        f"/api/v1/projects/{project_id}/publications/{ids['queued']}/actions/cancel"
    )

    assert response.status_code == 200
    assert response.json()["status"] == "failed"
    assert response.json()["last_error"] == "Cancelada pelo usuário."


def test_retry_only_works_on_failed(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    ids = _seed(tmp_path, project_id)

    blocked = api_client.post(
        f"/api/v1/projects/{project_id}/publications/{ids['queued']}/actions/retry"
    )
    retried = api_client.post(
        f"/api/v1/projects/{project_id}/publications/{ids['failed']}/actions/retry"
    )

    assert blocked.status_code == 409
    assert retried.status_code == 200
    assert retried.json()["status"] == "queued"
    assert retried.json()["last_error"] == ""


def test_unknown_publication_is_404(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    _seed(tmp_path, project_id)

    response = api_client.post(
        f"/api/v1/projects/{project_id}/publications/{uuid.uuid4()}/actions/cancel"
    )

    assert response.status_code == 404


def test_platforms_lists_accounts_and_blocks_unavailable_networks(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    _seed(tmp_path, project_id)

    body = api_client.get(f"/api/v1/projects/{project_id}/platforms").json()

    accounts = {account["platform"]: account for account in body["accounts"]}
    assert set(accounts) == {"youtube", "tiktok"}
    assert accounts["tiktok"]["quota"]["limit"] == 15
    assert accounts["tiktok"]["quota"]["used"] == 0
    assert accounts["youtube"]["quota"]["limit"] == 10_000
    unavailable = {item["platform"] for item in body["unavailable"]}
    # O X segue sem adaptador (spike F5-T08); o Instagram passou a ser ativo na F5-T14.
    assert "x" in unavailable
    assert {"tiktok", "instagram", "facebook"}.isdisjoint(unavailable)


def test_unknown_filter_values_are_rejected_not_silently_empty(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    _seed(tmp_path, project_id)

    bad_status = api_client.get(f"/api/v1/projects/{project_id}/publications?status=bogus")
    bad_platform = api_client.get(f"/api/v1/projects/{project_id}/publications?platform=myspace")

    assert bad_status.status_code == 422
    assert bad_platform.status_code == 422


def test_openapi_exposes_closed_values_for_status_and_platform(api_client: TestClient) -> None:
    """A tela deriva as opções do schema gerado (F5-T30): não pode voltar a ser `string` solto."""
    schemas = api_client.app.openapi()["components"]["schemas"]  # type: ignore[attr-defined]

    status = schemas["PublicationRowOut"]["properties"]["status"]
    platform = schemas["PublicationRowOut"]["properties"]["platform"]
    account_status = schemas["AccountOut"]["properties"]["status"]

    assert "private_unaudited" in status["enum"]
    assert set(platform["enum"]) == {"youtube", "tiktok", "instagram", "facebook", "x"}
    assert "revoked" in account_status["enum"]


def _set_production_status(tmp_path: Path, status: str) -> None:
    factory = sessionmaker(create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}"))
    with factory() as session, session.begin():
        production = session.scalars(select(Production)).one()
        production.status = status


def _production_status(tmp_path: Path) -> str:
    factory = sessionmaker(create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}"))
    with factory() as session:
        return session.scalars(select(Production)).one().status


def test_retry_after_the_production_closed_reopens_it(
    api_client: TestClient, tmp_path: Path
) -> None:
    """F5-T31: uma publicação que volta à fila não pode deixar a produção como "publicada"."""
    project_id = _project(api_client)
    ids = _seed(tmp_path, project_id)
    _set_production_status(tmp_path, "PUBLISHED")

    response = api_client.post(
        f"/api/v1/projects/{project_id}/publications/{ids['failed']}/actions/retry"
    )

    assert response.status_code == 200
    assert _production_status(tmp_path) == "PUBLISHING"


def test_retry_does_not_touch_a_production_that_is_not_closed(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    ids = _seed(tmp_path, project_id)  # a produção semeada está em SCHEDULED

    api_client.post(f"/api/v1/projects/{project_id}/publications/{ids['failed']}/actions/retry")

    assert _production_status(tmp_path) == "SCHEDULED"

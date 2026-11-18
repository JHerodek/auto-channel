import sqlite3
import uuid
from pathlib import Path
from typing import cast

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import String, select
from sqlalchemy.orm import Mapped, mapped_column

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.db.base import Base, IdMixin, ProjectScopedMixin


class Note(IdMixin, ProjectScopedMixin, Base):
    """Tabela só de teste, para provar isolamento e cascata (modelo das próximas tarefas)."""

    __tablename__ = "test_notes"

    body: Mapped[str] = mapped_column(String(40))


def _add_probe_routes(client: TestClient) -> None:
    app = cast(FastAPI, client.app)

    async def list_notes(context: ProjectContextDep, session: SessionDep) -> list[str]:
        result = await session.execute(
            select(Note.body).where(Note.project_id == context.project_id)
        )
        return list(result.scalars().all())

    async def add_note(
        body: str, context: ProjectContextDep, session: SessionDep
    ) -> dict[str, str]:
        session.add(Note(project_id=context.project_id, body=body))
        await session.flush()
        return {"ok": body}

    app.add_api_route("/api/v1/projects/{project_id}/probe", list_notes, methods=["GET"])
    app.add_api_route("/api/v1/projects/{project_id}/probe", add_note, methods=["POST"])


def _create(client: TestClient, name: str, **extra: str) -> dict[str, object]:
    response = client.post("/api/v1/projects", json={"name": name, **extra})
    assert response.status_code == 201, response.text
    body: dict[str, object] = response.json()
    return body


def test_create_project_returns_201_with_location_and_derived_slug(
    api_client: TestClient,
) -> None:
    response = api_client.post(
        "/api/v1/projects",
        json={"name": "NutriçãoMente", "niche": "saúde mental", "language": "pt-BR"},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["slug"] == "nutricaomente"
    assert body["status"] == "active"
    assert body["automation_level"] == 1
    assert response.headers["location"] == f"/api/v1/projects/{body['id']}"


def test_same_name_without_slug_gets_a_numbered_slug(api_client: TestClient) -> None:
    first = _create(api_client, "Canal Um")

    second = api_client.post("/api/v1/projects", json={"name": "Canal Um"})
    third = api_client.post("/api/v1/projects", json={"name": "Canal Um"})

    assert first["slug"] == "canal-um"
    assert second.status_code == 201
    assert second.json()["slug"] == "canal-um-2"
    assert third.json()["slug"] == "canal-um-3"


def test_explicit_slug_already_taken_is_a_conflict(api_client: TestClient) -> None:
    _create(api_client, "Canal Um")

    response = api_client.post("/api/v1/projects", json={"name": "Outro", "slug": "canal-um"})

    assert response.status_code == 409
    assert response.json()["code"] == "project.slug_taken"


def test_long_name_gets_a_valid_truncated_slug(api_client: TestClient) -> None:
    response = api_client.post("/api/v1/projects", json={"name": "Nome muito longo " * 7})

    assert response.status_code == 201
    slug = response.json()["slug"]
    assert len(slug) <= 40
    assert not slug.endswith("-")


def test_very_short_name_still_gets_a_valid_slug(api_client: TestClient) -> None:
    response = api_client.post("/api/v1/projects", json={"name": "Ab"})

    assert response.status_code == 201
    assert response.json()["slug"] == "ab-canal"


def test_patch_can_clear_a_nullable_field_but_not_a_required_one(api_client: TestClient) -> None:
    project = api_client.post(
        "/api/v1/projects", json={"name": "Canal Um", "niche": "tecnologia"}
    ).json()

    cleared = api_client.patch(f"/api/v1/projects/{project['id']}", json={"niche": None})
    kept = api_client.patch(f"/api/v1/projects/{project['id']}", json={"name": None})

    assert cleared.json()["niche"] is None
    assert kept.json()["name"] == "Canal Um"


def test_invalid_timezone_is_rejected_on_create_and_update(api_client: TestClient) -> None:
    created = api_client.post(
        "/api/v1/projects", json={"name": "Canal Um", "timezone": "Marte/Olympus"}
    )
    project = _create(api_client, "Canal Dois")
    updated = api_client.patch(f"/api/v1/projects/{project['id']}", json={"timezone": "nao/existe"})

    assert created.status_code == 422
    assert updated.status_code == 422


def test_delete_also_removes_the_project_settings_layers(api_client: TestClient) -> None:
    project = _create(api_client, "Canal Um")
    api_client.put(f"/api/v1/projects/{project['id']}/settings/ai", json={"model": "x"})

    deleted = api_client.delete(
        f"/api/v1/projects/{project['id']}", params={"confirm": str(project["slug"])}
    )
    (row,) = api_client.get("/api/v1/audit-logs", params={"action": "project.delete"}).json()[
        "items"
    ]

    assert deleted.status_code == 204
    assert row["after"] == {"removed_credentials": 0, "removed_settings": 1}
    assert row["actor_id"] == "local"
    assert row["ip"] is not None


def test_project_layer_of_a_global_only_namespace_is_refused_on_read(
    api_client: TestClient,
) -> None:
    project = _create(api_client, "Canal Um")

    response = api_client.get(f"/api/v1/projects/{project['id']}/settings/render")

    assert response.status_code == 422


def test_invalid_slug_is_rejected(api_client: TestClient) -> None:
    response = api_client.post("/api/v1/projects", json={"name": "x", "slug": "Ab"})

    assert response.status_code == 422
    assert response.json()["code"] == "project.invalid_slug"


def test_unknown_project_is_404(api_client: TestClient) -> None:
    response = api_client.get(f"/api/v1/projects/{uuid.uuid4()}")

    assert response.status_code == 404
    assert response.json()["code"] == "project.not_found"


def test_list_paginates_with_cursor(api_client: TestClient) -> None:
    for name in ["alpha", "beta", "gamma"]:
        _create(api_client, name)

    first = api_client.get("/api/v1/projects", params={"limit": 2}).json()
    second = api_client.get(
        "/api/v1/projects", params={"limit": 2, "cursor": first["next_cursor"]}
    ).json()

    # Empates de created_at são desempatados pelo id; o teste confere cobertura sem repetição.
    assert len(first["items"]) == 2
    assert first["next_cursor"] is not None
    assert len(second["items"]) == 1
    assert second["next_cursor"] is None
    names = [p["name"] for p in first["items"] + second["items"]]
    assert sorted(names) == ["alpha", "beta", "gamma"]


def test_patch_updates_fields(api_client: TestClient) -> None:
    project = _create(api_client, "Canal")

    response = api_client.patch(f"/api/v1/projects/{project['id']}", json={"niche": "finanças"})

    assert response.status_code == 200
    assert response.json()["niche"] == "finanças"
    assert response.json()["slug"] == project["slug"]


def test_archive_and_restore_follow_state_machine(api_client: TestClient) -> None:
    project = _create(api_client, "Canal")
    base = f"/api/v1/projects/{project['id']}/actions"

    archived = api_client.post(f"{base}/archive")
    again = api_client.post(f"{base}/archive")
    restored = api_client.post(f"{base}/restore")

    assert archived.json()["status"] == "archived"
    assert again.status_code == 409
    assert restored.json()["status"] == "active"


def test_delete_requires_matching_confirm(api_client: TestClient) -> None:
    project = _create(api_client, "Canal Apagar")
    url = f"/api/v1/projects/{project['id']}"

    missing = api_client.delete(url)
    wrong = api_client.delete(url, params={"confirm": "outro"})

    assert missing.status_code == 400
    assert missing.json()["code"] == "project.confirm_required"
    assert wrong.status_code == 400
    assert api_client.get(url).status_code == 200


def test_delete_with_confirm_removes_project_and_cascades(
    api_client: TestClient, tmp_path: Path
) -> None:
    _add_probe_routes(api_client)
    project = _create(api_client, "Canal Cascata")
    project_id = str(project["id"])
    api_client.post(f"/api/v1/projects/{project_id}/probe", params={"body": "nota"})

    response = api_client.delete(
        f"/api/v1/projects/{project_id}", params={"confirm": str(project["slug"])}
    )

    assert response.status_code == 204
    assert api_client.get(f"/api/v1/projects/{project_id}").status_code == 404
    with sqlite3.connect(tmp_path / "api.db") as conn:
        remaining = conn.execute(
            "SELECT COUNT(*) FROM test_notes WHERE project_id = ?",
            (uuid.UUID(project_id).hex,),
        ).fetchone()
    assert remaining == (0,)


def test_each_project_sees_only_its_own_rows(api_client: TestClient) -> None:
    _add_probe_routes(api_client)
    project_a = str(_create(api_client, "Projeto A")["id"])
    project_b = str(_create(api_client, "Projeto B")["id"])
    api_client.post(f"/api/v1/projects/{project_a}/probe", params={"body": "so-do-A"})
    api_client.post(f"/api/v1/projects/{project_b}/probe", params={"body": "so-do-B"})

    seen_by_a = api_client.get(f"/api/v1/projects/{project_a}/probe").json()
    seen_by_b = api_client.get(f"/api/v1/projects/{project_b}/probe").json()

    assert seen_by_a == ["so-do-A"]
    assert seen_by_b == ["so-do-B"]


def test_export_contains_project_without_credentials(api_client: TestClient) -> None:
    project = _create(api_client, "Canal Exporta")

    response = api_client.get(f"/api/v1/projects/{project['id']}/export")

    assert response.status_code == 200
    assert response.headers["content-disposition"] == (
        f'attachment; filename="{project["slug"]}-export.json"'
    )
    body = response.json()
    assert body["project"]["slug"] == project["slug"]
    assert body["settings"] == []
    assert "exported_at" in body
    assert "api_key" not in response.text
    assert "encrypted" not in response.text


def test_export_lists_project_settings_layers(api_client: TestClient) -> None:
    project = _create(api_client, "Canal Com Settings")
    api_client.put(f"/api/v1/projects/{project['id']}/settings/ai", json={"model": "modelo-x"})

    body = api_client.get(f"/api/v1/projects/{project['id']}/export").json()

    assert body["settings"] == [{"namespace": "ai", "value": {"model": "modelo-x"}, "version": 1}]
    assert "api_key" not in api_client.get(f"/api/v1/projects/{project['id']}/export").text

"""Caixa de comentários pela API (F3-T07b) com banco SQLite real. Sem YouTube."""

import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.approval import Approval
from autochannel.db.models.audit_log import AuditLog
from autochannel.db.models.comment import Comment
from autochannel.db.models.comment_reply import CommentReply
from autochannel.db.models.job import Job
from autochannel.db.models.production import Production
from autochannel.db.models.publication import Publication
from autochannel.db.models.social_account import SocialAccount


def _project(client: TestClient, slug: str) -> str:
    response = client.post("/api/v1/projects", json={"name": "Canal Sono", "slug": slug})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _seed(tmp_path: Path, project_id: str) -> dict[str, str]:
    """Três comentários: um com rascunho, um sinalizado (sem rascunho) e um novo."""
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    project = uuid.UUID(project_id)
    now = utcnow()
    ids = {"production": uuid.uuid4(), "account": uuid.uuid4(), "publication": uuid.uuid4()}
    ids.update({name: uuid.uuid4() for name in ("drafted", "flagged", "new")})
    with sessionmaker(engine)() as session, session.begin():
        session.add(
            Production(
                id=ids["production"],
                project_id=project,
                working_title="Sono",
                status="PUBLISHED",
                target_duration_s=300.0,
                created_at=now,
                updated_at=now,
            )
        )
        session.add(
            SocialAccount(
                id=ids["account"],
                project_id=project,
                platform="youtube",
                external_account_id="UC-canal",
                status="connected",
                connected_at=now,
                created_at=now,
                updated_at=now,
            )
        )
        session.flush()
        session.add(
            Publication(
                id=ids["publication"],
                project_id=project,
                production_id=ids["production"],
                social_account_id=ids["account"],
                format="long",
                status="uploaded",
                external_id="vid-1",
                use_native_schedule=True,
                created_at=now,
                updated_at=now,
            )
        )
        session.flush()
        for name, status, flags, text in (
            ("drafted", "drafted", [], "Adorei o vídeo"),
            ("flagged", "flagged", ["crisis"], "quero morrer"),
            ("new", "new", [], "Qual a próxima aula?"),
        ):
            session.add(
                Comment(
                    id=ids[name],
                    project_id=project,
                    publication_id=ids["publication"],
                    external_id=f"ext-{name}",
                    author_name="Fã",
                    text=text,
                    published_at=now,
                    risk_flags=flags,
                    status=status,
                    created_at=now,
                    updated_at=now,
                )
            )
        session.flush()
        session.add(
            CommentReply(
                project_id=project,
                comment_id=ids["drafted"],
                draft_text="Obrigada!",
                model="fake-model",
                status="draft",
                created_at=now,
                updated_at=now,
            )
        )
    engine.dispose()
    return {name: str(value) for name, value in ids.items()}


def test_list_shows_comments_with_their_latest_reply(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client, "canal-sono")
    ids = _seed(tmp_path, project_id)

    response = api_client.get(f"/api/v1/projects/{project_id}/comments")
    drafted = api_client.get(f"/api/v1/projects/{project_id}/comments?status=drafted")

    assert response.status_code == 200, response.text
    assert len(response.json()) == 3
    assert [item["id"] for item in drafted.json()] == [ids["drafted"]]
    assert drafted.json()[0]["reply"]["draft_text"] == "Obrigada!"


def test_approving_a_draft_queues_the_send_and_audits_without_the_text(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client, "canal-sono")
    ids = _seed(tmp_path, project_id)

    response = api_client.post(
        f"/api/v1/projects/{project_id}/comments/{ids['drafted']}/actions/approve-reply",
        json={"text": "Obrigada, Fã! Próximo vídeo sai semana que vem."},
    )

    assert response.status_code == 202, response.text
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    with sessionmaker(engine)() as session:
        reply = session.scalars(select(CommentReply)).one()
        jobs = session.scalars(select(Job).where(Job.type == "engagement.send_reply")).all()
        approvals = session.scalars(select(Approval).where(Approval.stage == "comment_reply")).all()
        audits = session.scalars(
            select(AuditLog).where(AuditLog.action == "comment.reply_approved")
        ).all()
    engine.dispose()
    assert reply.status == "approved"
    assert reply.final_text == "Obrigada, Fã! Próximo vídeo sai semana que vem."
    assert len(jobs) == 1
    assert len(approvals) == 1
    assert len(audits) == 1
    assert "Próximo vídeo" not in str(audits[0].after)


def test_flagged_comment_needs_human_text_and_confirmation(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client, "canal-sono")
    ids = _seed(tmp_path, project_id)
    url = f"/api/v1/projects/{project_id}/comments/{ids['flagged']}/actions/approve-reply"

    no_confirmation = api_client.post(url, json={"text": "Procure ajuda agora."})
    no_text = api_client.post(url, json={"confirm_flagged": True})
    ok = api_client.post(url, json={"text": "Procure ajuda agora.", "confirm_flagged": True})

    assert no_confirmation.status_code == 422
    assert no_text.status_code == 422
    assert ok.status_code == 202, ok.text


def test_comment_without_draft_cannot_be_approved_and_can_be_ignored_once(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client, "canal-sono")
    ids = _seed(tmp_path, project_id)

    too_early = api_client.post(
        f"/api/v1/projects/{project_id}/comments/{ids['new']}/actions/approve-reply", json={}
    )
    ignored = api_client.post(f"/api/v1/projects/{project_id}/comments/{ids['new']}/actions/ignore")
    again = api_client.post(f"/api/v1/projects/{project_id}/comments/{ids['new']}/actions/ignore")

    assert too_early.status_code == 409
    assert ignored.status_code == 200
    assert ignored.json()["status"] == "ignored"
    assert again.status_code == 409


def test_comments_are_only_reachable_through_their_own_project(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client, "canal-sono")
    other_id = _project(api_client, "canal-outro")
    ids = _seed(tmp_path, project_id)

    response = api_client.post(f"/api/v1/projects/{other_id}/comments/{ids['new']}/actions/ignore")

    assert response.status_code == 404


def test_approving_twice_is_refused_and_queues_one_send(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client, "canal-sono")
    ids = _seed(tmp_path, project_id)
    url = f"/api/v1/projects/{project_id}/comments/{ids['drafted']}/actions/approve-reply"

    first = api_client.post(url, json={"text": "Obrigada!"})
    second = api_client.post(url, json={"text": "Obrigada de novo!"})

    assert first.status_code == 202, first.text
    assert second.status_code == 409
    assert second.json()["code"] == "comment.already_answered"
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    with sessionmaker(engine)() as session:
        assert (
            len(session.scalars(select(Job).where(Job.type == "engagement.send_reply")).all()) == 1
        )
        assert len(session.scalars(select(CommentReply)).all()) == 1
    engine.dispose()


def test_platform_filter_narrows_the_list(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client, "canal-sono")
    ids = _seed(tmp_path, project_id)
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    with sessionmaker(engine)() as session, session.begin():
        comment = session.get(Comment, uuid.UUID(ids["new"]))
        assert comment is not None
        comment.platform = "tiktok"
    engine.dispose()
    base = f"/api/v1/projects/{project_id}/comments"

    youtube = api_client.get(f"{base}?platform=youtube").json()
    tiktok = api_client.get(f"{base}?platform=tiktok").json()
    bad = api_client.get(f"{base}?platform=You%20Tube")

    assert {item["id"] for item in youtube} == {ids["drafted"], ids["flagged"]}
    assert [item["id"] for item in tiktok] == [ids["new"]]
    assert bad.status_code == 422


def test_new_suggestion_queues_a_fresh_draft_job_each_attempt(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client, "canal-sono")
    ids = _seed(tmp_path, project_id)
    url = f"/api/v1/projects/{project_id}/comments/{ids['drafted']}/actions/regenerate-draft"

    first = api_client.post(url)
    second = api_client.post(url)

    assert first.status_code == 202, first.text
    assert second.status_code == 202
    assert first.json()["job_id"] != second.json()["job_id"]
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    with sessionmaker(engine)() as session:
        jobs = session.scalars(select(Job).where(Job.type == "engagement.draft_reply")).all()
        assert len(jobs) == 2
        assert all(job.payload["regenerate"] is True for job in jobs)
        assert session.scalars(select(Job).where(Job.type == "engagement.send_reply")).all() == []
    engine.dispose()


def test_new_suggestion_is_refused_for_flagged_and_undrafted_comments(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client, "canal-sono")
    ids = _seed(tmp_path, project_id)
    base = f"/api/v1/projects/{project_id}/comments"

    flagged = api_client.post(f"{base}/{ids['flagged']}/actions/regenerate-draft")
    undrafted = api_client.post(f"{base}/{ids['new']}/actions/regenerate-draft")
    missing = api_client.post(f"{base}/{uuid.uuid4()}/actions/regenerate-draft")

    assert flagged.status_code == 409
    assert flagged.json()["code"] == "comment.flagged_no_draft"
    assert undrafted.status_code == 409
    assert missing.status_code == 404
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    with sessionmaker(engine)() as session:
        assert session.scalars(select(Job).where(Job.type == "engagement.draft_reply")).all() == []
    engine.dispose()

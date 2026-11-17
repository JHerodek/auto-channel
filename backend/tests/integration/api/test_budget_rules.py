from datetime import UTC, date, datetime

from fastapi.testclient import TestClient


def _project(client: TestClient) -> str:
    project_id: str = client.post("/api/v1/projects", json={"name": "Canal Custo"}).json()["id"]
    return project_id


def test_provider_names_are_normalized_so_cases_do_not_create_two_caps(
    full_client: TestClient,
) -> None:
    base = f"/api/v1/projects/{_project(full_client)}/budgets"

    full_client.put(base, json=[{"provider": "Gemini", "limit_usd": "5.00"}])
    again = full_client.put(base, json=[{"provider": " gemini ", "limit_usd": "9.00"}])

    budgets = again.json()
    assert len(budgets) == 1
    assert budgets[0]["provider"] == "gemini"
    assert budgets[0]["limit_usd"] == 9.0


def test_project_wide_budget_is_upserted_not_duplicated(full_client: TestClient) -> None:
    base = f"/api/v1/projects/{_project(full_client)}/budgets"

    full_client.put(base, json=[{"limit_usd": "10.00"}])
    again = full_client.put(base, json=[{"limit_usd": "12.00"}])

    assert [b["provider"] for b in again.json()] == [None]
    assert again.json()[0]["limit_usd"] == 12.0


def test_budget_can_be_deleted_only_from_its_own_project(full_client: TestClient) -> None:
    mine = _project(full_client)
    other = _project(full_client)
    created = full_client.put(
        f"/api/v1/projects/{mine}/budgets", json=[{"provider": "veo", "limit_usd": "5.00"}]
    ).json()
    budget_id = created[0]["id"]

    wrong_project = full_client.delete(f"/api/v1/projects/{other}/budgets/{budget_id}")
    right_project = full_client.delete(f"/api/v1/projects/{mine}/budgets/{budget_id}")

    assert wrong_project.status_code == 404
    assert right_project.status_code == 204
    assert full_client.get(f"/api/v1/projects/{mine}/budgets").json() == []


def test_budget_changes_are_audited_with_actor_and_ip(full_client: TestClient) -> None:
    project = _project(full_client)
    created = full_client.put(
        f"/api/v1/projects/{project}/budgets", json=[{"provider": "veo", "limit_usd": "5.00"}]
    ).json()
    full_client.delete(f"/api/v1/projects/{project}/budgets/{created[0]['id']}")

    rows = full_client.get("/api/v1/audit-logs", params={"limit": "200"}).json()["items"]
    budget_rows = [r for r in rows if r["action"].startswith("budget.")]

    assert [r["action"] for r in budget_rows] == ["budget.put", "budget.delete"]
    assert all(r["actor_id"] == "local" and r["ip"] for r in budget_rows)
    assert budget_rows[0]["after"]["limit_usd"] == 5.0


def test_summary_reports_the_project_wide_cap(full_client: TestClient) -> None:
    project = _project(full_client)
    full_client.put(f"/api/v1/projects/{project}/budgets", json=[{"limit_usd": "20.00"}])

    summary = full_client.get(
        f"/api/v1/projects/{project}/usage/summary", params={"month": "2026-11"}
    ).json()

    assert summary["project_limit_usd"] == 20.0
    assert summary["project_pct_used"] == 0.0


def test_budget_month_follows_the_project_timezone() -> None:
    from autochannel.jobs.registry import today_in

    # 01:30 UTC do dia 1º de dezembro ainda é 30 de novembro em São Paulo (UTC-3).
    moment = datetime(2026, 12, 1, 1, 30, tzinfo=UTC)

    assert today_in("America/Sao_Paulo", moment) == date(2026, 11, 30)
    assert today_in("UTC", moment) == date(2026, 12, 1)
    assert today_in("Fuso/Invalido", moment) == date(2026, 12, 1)  # cai em UTC, sem quebrar

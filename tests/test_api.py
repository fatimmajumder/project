from __future__ import annotations

import pytest

from app.db import get_session_factory
from app.services.runs import get_run, list_runs


@pytest.mark.asyncio
async def test_dashboard_index_renders(client) -> None:
    response = await client.get("/")

    assert response.status_code == 200
    assert "Versioned eval runs" in response.text


@pytest.mark.asyncio
async def test_api_create_runs_and_diff(client) -> None:
    baseline_response = await client.post(
        "/api/runs",
        json={
            "suite_name": "retrieval_seed",
            "executor_name": "keyword_retriever",
            "executor_version": "1.0.0",
        },
    )
    candidate_response = await client.post(
        "/api/runs",
        json={
            "suite_name": "retrieval_seed",
            "executor_name": "keyword_retriever",
            "executor_version": "1.1.0",
        },
    )

    assert baseline_response.status_code == 201
    assert candidate_response.status_code == 201

    baseline_payload = baseline_response.json()
    candidate_payload = candidate_response.json()

    assert baseline_payload["status"] == "completed"
    assert candidate_payload["status"] == "completed"

    diff_response = await client.get(
        "/api/diffs",
        params={
            "baseline_run_id": baseline_payload["id"],
            "candidate_run_id": candidate_payload["id"],
        },
    )

    assert diff_response.status_code == 200
    diff_payload = diff_response.json()
    assert diff_payload["primary_metric"] == "exact_match"
    assert any(item["slice_name"] == "multi-hop" for item in diff_payload["slice_regressions"])


@pytest.mark.asyncio
async def test_health_ready_reports_dependencies(client) -> None:
    response = await client.get("/api/health/ready")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["mode"] == "inline"
    assert payload["components"]["database"]["status"] == "ok"
    assert payload["components"]["artifacts"]["status"] == "ok"
    assert payload["components"]["redis"]["status"] == "skipped"


@pytest.mark.asyncio
async def test_api_rejects_invalid_run_request(client) -> None:
    response = await client.post(
        "/api/runs",
        json={
            "suite_name": "retrieval_seed",
            "executor_name": "keyword_retriever",
            "executor_version": "1.0.0",
            "concurrency": 0,
        },
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_api_marks_run_failed_when_enqueue_errors(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def boom(_: str) -> str:
        raise RuntimeError("redis unavailable")

    monkeypatch.setattr("app.api.routes.enqueue_run", boom)

    response = await client.post(
        "/api/runs",
        json={
            "suite_name": "retrieval_seed",
            "executor_name": "keyword_retriever",
            "executor_version": "1.0.0",
        },
    )

    assert response.status_code == 503
    payload = response.json()["detail"]

    async with get_session_factory()() as session:
        runs = await list_runs(session)
        persisted = await get_run(session, payload["run_id"])

    assert len(runs) == 1
    assert persisted is not None
    assert persisted.status.value == "failed"
    assert "redis unavailable" in (persisted.error_message or "")

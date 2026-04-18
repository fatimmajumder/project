from __future__ import annotations

from pathlib import Path

import pytest

from app.artifacts import ArtifactStore
from app.config import get_settings
from app.db import get_session_factory
from app.evals.registry import get_suite
from app.models import RunStatus
from app.schemas import RunCreateRequest
from app.services.runs import (
    RunExecutor,
    create_replay,
    create_run,
    get_run,
    get_run_artifacts,
    get_run_cases,
)


@pytest.mark.asyncio
async def test_run_execution_persists_summary_and_artifacts(db_session) -> None:
    request = RunCreateRequest(
        suite_name="retrieval_seed",
        executor_name="keyword_retriever",
        executor_version="1.0.0",
    )
    run = await create_run(db_session, request)

    settings = get_settings()
    executor = RunExecutor(get_session_factory(), ArtifactStore(settings.artifacts_root))
    await executor.execute_run(run.id)

    async with get_session_factory()() as session:
        refreshed = await get_run(session, run.id)
        cases = await get_run_cases(session, run.id)
        artifacts = await get_run_artifacts(session, run.id)

    assert refreshed is not None
    assert refreshed.status == RunStatus.COMPLETED
    assert refreshed.summary_json is not None
    assert refreshed.summary_json["metrics"]["exact_match"] == 1.0
    assert len(cases) == 4
    assert len(artifacts) == 6

    artifact_root = Path(settings.artifacts_root)
    assert (artifact_root / "runs" / run.id / "config.json").exists()
    assert (artifact_root / "runs" / run.id / "summary.json").exists()


@pytest.mark.asyncio
async def test_replay_hits_cache_and_preserves_lineage(db_session) -> None:
    request = RunCreateRequest(
        suite_name="retrieval_seed",
        executor_name="keyword_retriever",
        executor_version="1.0.0",
    )
    baseline = await create_run(db_session, request)

    settings = get_settings()
    executor = RunExecutor(get_session_factory(), ArtifactStore(settings.artifacts_root))
    await executor.execute_run(baseline.id)

    replay = await create_replay(db_session, baseline.id)
    await executor.execute_run(replay.id)

    async with get_session_factory()() as session:
        refreshed = await get_run(session, replay.id)
        cases = await get_run_cases(session, replay.id)

    assert refreshed is not None
    assert refreshed.replay_of_run_id == baseline.id
    assert refreshed.root_run_id == baseline.root_run_id
    assert refreshed.cache_hits == refreshed.total_cases
    assert all(case.cached for case in cases)


@pytest.mark.asyncio
async def test_failed_cases_reduce_summary_scores(
    db_session, monkeypatch: pytest.MonkeyPatch
) -> None:
    request = RunCreateRequest(
        suite_name="retrieval_seed",
        executor_name="keyword_retriever",
        executor_version="1.0.0",
    )
    run = await create_run(db_session, request)

    suite = get_suite("retrieval_seed")
    original_execute_case = suite.execute_case

    async def flaky_execute_case(
        executor_version: str,
        case,
        parameters,
    ):
        if case.id == "retrieval-003":
            raise RuntimeError("injected evaluator failure")
        return await original_execute_case(executor_version, case, parameters)

    monkeypatch.setattr(suite, "execute_case", flaky_execute_case)

    settings = get_settings()
    executor = RunExecutor(get_session_factory(), ArtifactStore(settings.artifacts_root))
    await executor.execute_run(run.id)

    async with get_session_factory()() as session:
        refreshed = await get_run(session, run.id)

    assert refreshed is not None
    assert refreshed.summary_json is not None
    assert refreshed.failed_cases == 1
    assert refreshed.summary_json["metrics"]["exact_match"] == 0.75
    assert refreshed.summary_json["metrics"]["failure_rate"] == 0.25
    assert refreshed.summary_json["slices"]["long-context"]["metrics"]["exact_match"] == 0.0


@pytest.mark.asyncio
async def test_reexecuting_failed_run_resets_case_state(db_session) -> None:
    request = RunCreateRequest(
        suite_name="retrieval_seed",
        executor_name="keyword_retriever",
        executor_version="1.0.0",
    )
    run = await create_run(db_session, request)

    settings = get_settings()
    executor = RunExecutor(get_session_factory(), ArtifactStore(settings.artifacts_root))
    await executor.execute_run(run.id)

    async with get_session_factory()() as session:
        persisted = await get_run(session, run.id)
        assert persisted is not None
        persisted.status = RunStatus.FAILED
        persisted.error_message = "force retry"
        await session.commit()

    await executor.execute_run(run.id)

    async with get_session_factory()() as session:
        refreshed = await get_run(session, run.id)
        cases = await get_run_cases(session, run.id)
        artifacts = await get_run_artifacts(session, run.id)

    assert refreshed is not None
    assert refreshed.status == RunStatus.COMPLETED
    assert len(cases) == 4
    assert len(artifacts) == 6
    assert refreshed.cache_hits == refreshed.total_cases

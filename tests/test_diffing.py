from __future__ import annotations

import pytest

from app.artifacts import ArtifactStore
from app.config import get_settings
from app.db import get_session_factory
from app.schemas import RunCreateRequest
from app.services.runs import RunExecutor, build_run_diff, create_run, get_run, get_run_cases


@pytest.mark.asyncio
async def test_diff_flags_slice_regressions(db_session) -> None:
    settings = get_settings()
    executor = RunExecutor(get_session_factory(), ArtifactStore(settings.artifacts_root))

    baseline = await create_run(
        db_session,
        RunCreateRequest(
            suite_name="retrieval_seed",
            executor_name="keyword_retriever",
            executor_version="1.0.0",
        ),
    )
    candidate = await create_run(
        db_session,
        RunCreateRequest(
            suite_name="retrieval_seed",
            executor_name="keyword_retriever",
            executor_version="1.1.0",
        ),
    )

    await executor.execute_run(baseline.id)
    await executor.execute_run(candidate.id)

    async with get_session_factory()() as session:
        baseline_run = await get_run(session, baseline.id)
        candidate_run = await get_run(session, candidate.id)
        baseline_cases = await get_run_cases(session, baseline.id)
        candidate_cases = await get_run_cases(session, candidate.id)

    assert baseline_run is not None
    assert candidate_run is not None

    diff = build_run_diff(baseline_run, candidate_run, baseline_cases, candidate_cases)

    assert diff.primary_metric == "exact_match"
    assert any(item.slice_name == "multi-hop" for item in diff.slice_regressions)
    assert any(item.slice_name == "long-context" for item in diff.slice_regressions)

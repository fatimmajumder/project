from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_db, get_session_factory
from app.evals.registry import list_suites
from app.queue import enqueue_run
from app.schemas import (
    RunCreateRequest,
    RunDiffResponse,
    RunReplayRequest,
    RunResponse,
    SuiteResponse,
)
from app.services.health import build_readiness_report
from app.services.runs import (
    build_run_diff,
    create_replay,
    create_run,
    get_run,
    get_run_artifacts,
    get_run_cases,
    list_runs,
    mark_run_submission_failed,
    serialize_run,
)

router = APIRouter(prefix="/api")


@router.get("/health")
async def healthcheck() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health/live")
async def liveness() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health/ready")
async def readiness(response: Response) -> dict[str, object]:
    settings = get_settings()
    report, ready = await build_readiness_report(
        session_factory=get_session_factory(),
        settings=settings,
    )
    response.status_code = status.HTTP_200_OK if ready else status.HTTP_503_SERVICE_UNAVAILABLE
    return report


@router.get("/suites", response_model=list[SuiteResponse])
async def suites() -> list[SuiteResponse]:
    return [SuiteResponse.model_validate(item) for item in list_suites()]


@router.get("/runs", response_model=list[RunResponse])
async def runs(
    limit: int = Query(default=20, ge=1, le=100), session: AsyncSession = Depends(get_db)
) -> list[RunResponse]:
    records = await list_runs(session, limit=limit)
    return [serialize_run(run) for run in records]


@router.post("/runs", response_model=RunResponse, status_code=status.HTTP_201_CREATED)
async def create_run_endpoint(
    payload: RunCreateRequest,
    session: AsyncSession = Depends(get_db),
) -> RunResponse:
    try:
        run = await create_run(session, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    try:
        await enqueue_run(run.id)
    except Exception as exc:
        await mark_run_submission_failed(session, run, f"Failed to enqueue run: {exc}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "message": "Run was created but could not be dispatched.",
                "run_id": run.id,
                "error": str(exc),
            },
        ) from exc
    await session.refresh(run)
    return serialize_run(run)


@router.get("/runs/{run_id}", response_model=RunResponse)
async def run_detail(run_id: str, session: AsyncSession = Depends(get_db)) -> RunResponse:
    run = await get_run(session, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found.")
    cases = await get_run_cases(session, run_id)
    artifacts = await get_run_artifacts(session, run_id)
    return serialize_run(run, cases=cases, artifacts=artifacts)


@router.post(
    "/runs/{run_id}/replay", response_model=RunResponse, status_code=status.HTTP_201_CREATED
)
async def replay_run_endpoint(
    run_id: str,
    payload: RunReplayRequest,
    session: AsyncSession = Depends(get_db),
) -> RunResponse:
    try:
        replay = await create_replay(session, run_id, label=payload.label)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    try:
        await enqueue_run(replay.id)
    except Exception as exc:
        await mark_run_submission_failed(session, replay, f"Failed to enqueue run: {exc}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "message": "Replay was created but could not be dispatched.",
                "run_id": replay.id,
                "error": str(exc),
            },
        ) from exc
    await session.refresh(replay)
    return serialize_run(replay)


@router.get("/diffs", response_model=RunDiffResponse)
async def diff_runs(
    baseline_run_id: str,
    candidate_run_id: str,
    session: AsyncSession = Depends(get_db),
) -> RunDiffResponse:
    baseline = await get_run(session, baseline_run_id)
    candidate = await get_run(session, candidate_run_id)
    if baseline is None or candidate is None:
        raise HTTPException(status_code=404, detail="Both runs must exist.")

    try:
        return build_run_diff(
            baseline,
            candidate,
            await get_run_cases(session, baseline_run_id),
            await get_run_cases(session, candidate_run_id),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

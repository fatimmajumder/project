from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_db
from app.evals.registry import list_suites
from app.queue import enqueue_run
from app.schemas import RunCreateRequest
from app.services.runs import (
    build_run_diff,
    create_replay,
    create_run,
    get_comparison_candidates,
    get_lineage_runs,
    get_run,
    get_run_artifacts,
    get_run_cases,
    list_runs,
    mark_run_submission_failed,
    serialize_run,
)

templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent.parent / "templates"))
router = APIRouter(include_in_schema=False)


@router.get("/", response_class=HTMLResponse)
async def dashboard_index(
    request: Request, session: AsyncSession = Depends(get_db)
) -> HTMLResponse:
    settings = get_settings()
    runs = [serialize_run(run) for run in await list_runs(session)]
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "settings": settings,
            "suites": list_suites(),
            "runs": runs,
        },
    )


@router.post("/runs", response_class=HTMLResponse)
async def create_run_from_form(
    request: Request, session: AsyncSession = Depends(get_db)
) -> RedirectResponse:
    form = await request.form()
    try:
        parameters = json.loads(str(form.get("parameters_json") or "{}"))
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=400, detail=f"Parameters must be valid JSON: {exc.msg}"
        ) from exc

    payload = RunCreateRequest(
        label=str(form.get("label") or "") or None,
        suite_name=str(form.get("suite_name")),
        suite_version=str(form.get("suite_version") or "") or None,
        executor_name=str(form.get("executor_name")),
        executor_version=str(form.get("executor_version")),
        parameters=parameters,
        seed=int(form.get("seed") or 7),
        concurrency=int(form.get("concurrency") or 4),
        max_retries=int(form.get("max_retries") or 2),
        cache_enabled=form.get("cache_enabled") == "on",
    )

    try:
        run = await create_run(session, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    try:
        await enqueue_run(run.id)
    except Exception as exc:
        await mark_run_submission_failed(session, run, f"Failed to enqueue run: {exc}")
    return RedirectResponse(url=f"/runs/{run.id}", status_code=303)


@router.post("/runs/{run_id}/replay", response_class=HTMLResponse)
async def replay_run_from_form(
    run_id: str, session: AsyncSession = Depends(get_db)
) -> RedirectResponse:
    try:
        replay = await create_replay(session, run_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    try:
        await enqueue_run(replay.id)
    except Exception as exc:
        await mark_run_submission_failed(session, replay, f"Failed to enqueue run: {exc}")
    return RedirectResponse(url=f"/runs/{replay.id}", status_code=303)


@router.get("/runs/{run_id}", response_class=HTMLResponse)
async def dashboard_run_detail(
    run_id: str, request: Request, session: AsyncSession = Depends(get_db)
) -> HTMLResponse:
    settings = get_settings()
    run = await get_run(session, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found.")
    cases = await get_run_cases(session, run_id)
    artifacts = await get_run_artifacts(session, run_id)
    lineage_runs = await get_lineage_runs(session, run.root_run_id)
    comparison_candidates = await get_comparison_candidates(session, run)
    return templates.TemplateResponse(
        request,
        "run_detail.html",
        {
            "settings": settings,
            "run": serialize_run(run, cases=cases, artifacts=artifacts),
            "lineage_runs": [serialize_run(item) for item in lineage_runs],
            "comparison_candidates": [serialize_run(item) for item in comparison_candidates],
        },
    )


@router.get("/diff", response_class=HTMLResponse)
async def dashboard_diff(
    request: Request,
    baseline_id: str,
    candidate_id: str,
    session: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    baseline = await get_run(session, baseline_id)
    candidate = await get_run(session, candidate_id)
    if baseline is None or candidate is None:
        raise HTTPException(status_code=404, detail="Both runs must exist.")

    diff = build_run_diff(
        baseline,
        candidate,
        await get_run_cases(session, baseline_id),
        await get_run_cases(session, candidate_id),
    )
    return templates.TemplateResponse(
        request,
        "diff.html",
        {
            "baseline": serialize_run(baseline),
            "candidate": serialize_run(candidate),
            "diff": diff,
        },
    )

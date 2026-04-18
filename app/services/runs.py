from __future__ import annotations

import asyncio
import logging
from dataclasses import asdict
from time import perf_counter
from typing import Any
from uuid import uuid4

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.artifacts import ArtifactStore
from app.evals.base import BenchmarkCase, CaseExecutionResult, aggregate_summary
from app.evals.registry import get_suite
from app.hashing import stable_sha256
from app.models import Artifact, CaseStatus, ExecutionCache, Run, RunCase, RunStatus, utcnow
from app.schemas import (
    ArtifactResponse,
    CaseChange,
    MetricDelta,
    RunCaseResponse,
    RunConfigModel,
    RunCreateRequest,
    RunDiffResponse,
    RunResponse,
    SliceRegression,
)

logger = logging.getLogger(__name__)


def build_input_fingerprint(config: RunConfigModel, case: BenchmarkCase) -> str:
    return stable_sha256(
        {
            "suite_name": config.suite_name,
            "suite_version": config.suite_version,
            "executor_name": config.executor_name,
            "executor_version": config.executor_version,
            "seed": config.seed,
            "parameters": config.parameters,
            "case_id": case.id,
            "case_input": case.input,
        }
    )


def build_cache_key(config: RunConfigModel, case: BenchmarkCase) -> str:
    return build_input_fingerprint(config, case)


async def create_run(
    session: AsyncSession,
    request: RunCreateRequest,
    *,
    replay_of_run_id: str | None = None,
) -> Run:
    suite = get_suite(request.suite_name)
    suite_version = request.suite_version or suite.version
    if suite_version != suite.version:
        msg = (
            f"Unsupported suite version '{suite_version}' for {suite.name}; "
            f"current version is '{suite.version}'."
        )
        raise ValueError(msg)

    suite.validate_executor(request.executor_name, request.executor_version)
    config = request.to_config(suite_version)
    run_id = str(uuid4())
    root_run_id = run_id

    if replay_of_run_id:
        parent = await session.get(Run, replay_of_run_id)
        if parent is None:
            msg = f"Cannot replay missing run '{replay_of_run_id}'."
            raise ValueError(msg)
        root_run_id = parent.root_run_id

    run = Run(
        id=run_id,
        label=request.label,
        suite_name=suite.name,
        suite_version=suite.version,
        executor_name=request.executor_name,
        executor_version=request.executor_version,
        primary_metric=suite.primary_metric,
        status=RunStatus.QUEUED,
        config_json=config.model_dump(mode="json"),
        config_fingerprint=config.fingerprint(),
        dataset_fingerprint=suite.dataset_fingerprint,
        replay_of_run_id=replay_of_run_id,
        root_run_id=root_run_id,
        total_cases=len(suite.cases),
        completed_cases=0,
        failed_cases=0,
        cache_hits=0,
    )
    session.add(run)
    await session.commit()
    await session.refresh(run)
    logger.info(
        "Created run run_id=%s suite=%s executor=%s@%s fingerprint=%s",
        run.id,
        run.suite_name,
        run.executor_name,
        run.executor_version,
        run.config_fingerprint,
    )
    return run


async def create_replay(session: AsyncSession, run_id: str, label: str | None = None) -> Run:
    source = await session.get(Run, run_id)
    if source is None:
        msg = f"Run '{run_id}' not found."
        raise ValueError(msg)

    request = RunCreateRequest(
        label=label or f"Replay of {source.label or run_id[:8]}",
        suite_name=source.suite_name,
        suite_version=source.suite_version,
        executor_name=source.executor_name,
        executor_version=source.executor_version,
        parameters=source.config_json.get("parameters", {}),
        seed=source.config_json.get("seed", 7),
        concurrency=source.config_json.get("concurrency", 4),
        max_retries=source.config_json.get("max_retries", 2),
        cache_enabled=source.config_json.get("cache_enabled", True),
    )
    return await create_run(session, request, replay_of_run_id=run_id)


async def list_runs(session: AsyncSession, *, limit: int = 20) -> list[Run]:
    result = await session.execute(select(Run).order_by(Run.created_at.desc()).limit(limit))
    return list(result.scalars())


async def get_run(session: AsyncSession, run_id: str) -> Run | None:
    return await session.get(Run, run_id)


async def get_run_cases(session: AsyncSession, run_id: str) -> list[RunCase]:
    result = await session.execute(
        select(RunCase).where(RunCase.run_id == run_id).order_by(RunCase.case_id)
    )
    return list(result.scalars())


async def get_run_artifacts(session: AsyncSession, run_id: str) -> list[Artifact]:
    result = await session.execute(
        select(Artifact).where(Artifact.run_id == run_id).order_by(Artifact.name)
    )
    return list(result.scalars())


async def get_comparison_candidates(
    session: AsyncSession, run: Run, *, limit: int = 10
) -> list[Run]:
    result = await session.execute(
        select(Run)
        .where(
            Run.suite_name == run.suite_name,
            Run.status == RunStatus.COMPLETED,
            Run.id != run.id,
        )
        .order_by(Run.created_at.desc())
        .limit(limit)
    )
    return list(result.scalars())


async def get_lineage_runs(session: AsyncSession, root_run_id: str) -> list[Run]:
    result = await session.execute(
        select(Run).where(Run.root_run_id == root_run_id).order_by(Run.created_at.asc())
    )
    return list(result.scalars())


async def mark_run_submission_failed(
    session: AsyncSession,
    run: Run,
    error_message: str,
) -> Run:
    run.status = RunStatus.FAILED
    run.error_message = error_message
    run.finished_at = utcnow()
    await session.commit()
    await session.refresh(run)
    logger.error("Run submission failed run_id=%s error=%s", run.id, error_message)
    return run


def serialize_run_case(case: RunCase) -> RunCaseResponse:
    return RunCaseResponse(
        case_id=case.case_id,
        slices=list(case.slices_json or []),
        status=case.status.value,
        attempts=case.attempts,
        cached=case.cached,
        input_fingerprint=case.input_fingerprint,
        latency_ms=case.latency_ms,
        output=case.output_json,
        metrics=case.metrics_json or {},
        error_message=case.error_message,
        artifact_path=case.artifact_path,
    )


def serialize_artifact(artifact: Artifact) -> ArtifactResponse:
    return ArtifactResponse(
        name=artifact.name,
        scope=artifact.scope,
        path=artifact.path,
        sha256=artifact.sha256,
        byte_size=artifact.byte_size,
        content_type=artifact.content_type,
        metadata=artifact.metadata_json,
    )


def serialize_run(
    run: Run, *, cases: list[RunCase] | None = None, artifacts: list[Artifact] | None = None
) -> RunResponse:
    return RunResponse(
        id=run.id,
        label=run.label,
        suite_name=run.suite_name,
        suite_version=run.suite_version,
        executor_name=run.executor_name,
        executor_version=run.executor_version,
        primary_metric=run.primary_metric,
        status=run.status.value,
        config=run.config_json,
        config_fingerprint=run.config_fingerprint,
        dataset_fingerprint=run.dataset_fingerprint,
        replay_of_run_id=run.replay_of_run_id,
        root_run_id=run.root_run_id,
        summary=run.summary_json,
        error_message=run.error_message,
        total_cases=run.total_cases,
        completed_cases=run.completed_cases,
        failed_cases=run.failed_cases,
        cache_hits=run.cache_hits,
        created_at=run.created_at,
        started_at=run.started_at,
        finished_at=run.finished_at,
        cases=[serialize_run_case(case) for case in (cases or [])],
        artifacts=[serialize_artifact(artifact) for artifact in (artifacts or [])],
    )


def build_run_diff(
    baseline: Run,
    candidate: Run,
    baseline_cases: list[RunCase],
    candidate_cases: list[RunCase],
) -> RunDiffResponse:
    if baseline.suite_name != candidate.suite_name:
        msg = "Diffs require runs from the same benchmark suite."
        raise ValueError(msg)
    if baseline.summary_json is None or candidate.summary_json is None:
        msg = "Both runs must be completed before diffing."
        raise ValueError(msg)

    primary_metric = candidate.primary_metric
    baseline_metrics = baseline.summary_json.get("metrics", {})
    candidate_metrics = candidate.summary_json.get("metrics", {})
    all_metrics = sorted(set(baseline_metrics) | set(candidate_metrics))

    metric_deltas = [
        MetricDelta(
            metric=metric,
            baseline=baseline_metrics.get(metric, 0.0),
            candidate=candidate_metrics.get(metric, 0.0),
            delta=round(candidate_metrics.get(metric, 0.0) - baseline_metrics.get(metric, 0.0), 4),
        )
        for metric in all_metrics
    ]

    baseline_slices = baseline.summary_json.get("slices", {})
    candidate_slices = candidate.summary_json.get("slices", {})
    slice_regressions: list[SliceRegression] = []

    for slice_name in sorted(set(baseline_slices) | set(candidate_slices)):
        baseline_entry = baseline_slices.get(slice_name, {"metrics": {}, "count": 0})
        candidate_entry = candidate_slices.get(slice_name, {"metrics": {}, "count": 0})
        baseline_score = baseline_entry.get("metrics", {}).get(primary_metric, 0.0)
        candidate_score = candidate_entry.get("metrics", {}).get(primary_metric, 0.0)
        delta = round(candidate_score - baseline_score, 4)
        if delta < -0.05:
            severity = "high" if delta <= -0.2 else "medium"
            slice_regressions.append(
                SliceRegression(
                    slice_name=slice_name,
                    metric=primary_metric,
                    baseline=baseline_score,
                    candidate=candidate_score,
                    delta=delta,
                    count=max(baseline_entry.get("count", 0), candidate_entry.get("count", 0)),
                    severity=severity,
                )
            )

    baseline_case_lookup = {case.case_id: case for case in baseline_cases}
    changed_cases: list[CaseChange] = []
    for candidate_case in candidate_cases:
        baseline_case = baseline_case_lookup.get(candidate_case.case_id)
        if baseline_case is None:
            continue
        baseline_score = float((baseline_case.metrics_json or {}).get(primary_metric, 0.0))
        candidate_score = float((candidate_case.metrics_json or {}).get(primary_metric, 0.0))
        delta = round(candidate_score - baseline_score, 4)
        if delta != 0 or baseline_case.status != candidate_case.status:
            changed_cases.append(
                CaseChange(
                    case_id=candidate_case.case_id,
                    baseline_score=baseline_score,
                    candidate_score=candidate_score,
                    delta=delta,
                    baseline_status=baseline_case.status.value,
                    candidate_status=candidate_case.status.value,
                )
            )

    return RunDiffResponse(
        baseline_run_id=baseline.id,
        candidate_run_id=candidate.id,
        primary_metric=primary_metric,
        metric_deltas=metric_deltas,
        slice_regressions=slice_regressions,
        changed_cases=sorted(changed_cases, key=lambda item: (item.delta, item.case_id)),
    )


class RunExecutor:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        artifact_store: ArtifactStore,
    ) -> None:
        self.session_factory = session_factory
        self.artifact_store = artifact_store

    async def execute_run(self, run_id: str) -> None:
        async with self.session_factory() as session:
            run = await session.get(Run, run_id)
            if run is None:
                msg = f"Run '{run_id}' not found."
                raise ValueError(msg)
            if run.status == RunStatus.COMPLETED:
                logger.info("Skipping completed run run_id=%s", run_id)
                return
            if run.status == RunStatus.RUNNING:
                logger.info("Skipping duplicate in-flight run execution run_id=%s", run_id)
                return

            suite = get_suite(run.suite_name)
            config = RunConfigModel.model_validate(run.config_json)
            run_started_at = utcnow()
            run.status = RunStatus.RUNNING
            run.started_at = run_started_at
            run.finished_at = None
            run.error_message = None
            run.summary_json = None
            run.total_cases = len(suite.cases)
            run.completed_cases = 0
            run.failed_cases = 0
            run.cache_hits = 0
            await session.execute(delete(Artifact).where(Artifact.run_id == run_id))
            await session.execute(delete(RunCase).where(RunCase.run_id == run_id))
            await session.commit()
            logger.info(
                "Starting run execution run_id=%s suite=%s executor=%s@%s cases=%s",
                run_id,
                suite.name,
                config.executor_name,
                config.executor_version,
                len(suite.cases),
            )

        self.artifact_store.delete_run_directory(run_id)
        self.artifact_store.run_directory(run_id)
        config_artifact = self.artifact_store.write_json(
            f"runs/{run_id}/config.json",
            {
                "run_id": run_id,
                "config": config.model_dump(mode="json"),
                "config_fingerprint": config.fingerprint(),
                "dataset_fingerprint": suite.dataset_fingerprint,
            },
        )
        await self._persist_artifact(
            run_id=run_id,
            scope="run",
            name="config",
            path=config_artifact.relative_path,
            sha256=config_artifact.sha256,
            byte_size=config_artifact.byte_size,
            metadata={"kind": "run_config"},
        )

        results: list[CaseExecutionResult] = []
        semaphore = asyncio.Semaphore(max(config.concurrency, 1))

        async def execute_one(case: BenchmarkCase) -> None:
            async with semaphore:
                result = await self._execute_case(run_id, config, suite, case)
                results.append(result)
                await self._persist_case_result(run_id, case, result)

        try:
            await asyncio.gather(*(execute_one(case) for case in suite.cases))
            summary = aggregate_summary(results, primary_metric=suite.primary_metric)
            summary.update(
                {
                    "config_fingerprint": config.fingerprint(),
                    "dataset_fingerprint": suite.dataset_fingerprint,
                    "executor_name": suite.executor_name,
                    "executor_version": config.executor_version,
                    "runtime_ms": int((utcnow() - run_started_at).total_seconds() * 1000),
                }
            )
            summary_artifact = self.artifact_store.write_json(
                f"runs/{run_id}/summary.json", summary
            )
            async with self.session_factory() as session:
                run = await session.get(Run, run_id)
                if run is None:
                    return
                run.status = RunStatus.COMPLETED
                run.summary_json = summary
                run.finished_at = utcnow()
                session.add(
                    Artifact(
                        run_id=run_id,
                        case_row_id=None,
                        scope="run",
                        name="summary",
                        path=summary_artifact.relative_path,
                        sha256=summary_artifact.sha256,
                        byte_size=summary_artifact.byte_size,
                        metadata_json={"kind": "run_summary"},
                    )
                )
                await session.commit()
                logger.info(
                    "Completed run run_id=%s primary_score=%s failed_cases=%s cache_hits=%s",
                    run_id,
                    summary.get("primary_score"),
                    run.failed_cases,
                    run.cache_hits,
                )
        except Exception as exc:
            async with self.session_factory() as session:
                run = await session.get(Run, run_id)
                if run is None:
                    return
                run.status = RunStatus.FAILED
                run.error_message = str(exc)
                run.finished_at = utcnow()
                await session.commit()
            logger.exception("Run execution failed run_id=%s", run_id)
            raise

    async def _execute_case(
        self,
        run_id: str,
        config: RunConfigModel,
        suite: Any,
        case: BenchmarkCase,
    ) -> CaseExecutionResult:
        input_fingerprint = build_input_fingerprint(config, case)
        cache_key = build_cache_key(config, case)

        if config.cache_enabled:
            cached = await self._load_cache(cache_key)
            if cached is not None:
                logger.debug("Cache hit run_id=%s case_id=%s", run_id, case.id)
                return CaseExecutionResult(
                    case_id=case.id,
                    slices=case.slices,
                    input_fingerprint=input_fingerprint,
                    attempts=0,
                    cached=True,
                    status="completed",
                    latency_ms=0,
                    output=cached.output_json,
                    metrics=cached.metrics_json,
                )

        attempts = 0
        start = perf_counter()
        while attempts <= config.max_retries:
            attempts += 1
            try:
                output, metrics = await suite.execute_case(
                    config.executor_version, case, config.parameters
                )
                latency_ms = int((perf_counter() - start) * 1000)
                if config.cache_enabled:
                    await self._store_cache(
                        key=cache_key,
                        suite_name=suite.name,
                        suite_version=suite.version,
                        executor_name=config.executor_name,
                        executor_version=config.executor_version,
                        case_id=case.id,
                        input_fingerprint=input_fingerprint,
                        output=output,
                        metrics=metrics,
                    )
                return CaseExecutionResult(
                    case_id=case.id,
                    slices=case.slices,
                    input_fingerprint=input_fingerprint,
                    attempts=attempts,
                    cached=False,
                    status="completed",
                    latency_ms=latency_ms,
                    output=output,
                    metrics=metrics,
                )
            except Exception as exc:
                if attempts > config.max_retries:
                    return CaseExecutionResult(
                        case_id=case.id,
                        slices=case.slices,
                        input_fingerprint=input_fingerprint,
                        attempts=attempts,
                        cached=False,
                        status="failed",
                        latency_ms=int((perf_counter() - start) * 1000),
                        output=None,
                        metrics={},
                        error_message=str(exc),
                    )
                logger.debug(
                    "Retrying case run_id=%s case_id=%s attempt=%s error=%s",
                    run_id,
                    case.id,
                    attempts,
                    exc,
                )
                await asyncio.sleep(min(0.25 * attempts, 1.0))

        msg = f"Run {run_id} exhausted retries for case {case.id}."
        raise RuntimeError(msg)

    async def _persist_case_result(
        self, run_id: str, case: BenchmarkCase, result: CaseExecutionResult
    ) -> None:
        case_artifact = self.artifact_store.write_json(
            f"runs/{run_id}/cases/{case.id}.json",
            {
                "case_id": case.id,
                "slices": case.slices,
                "input": case.input,
                "expected": case.expected,
                **asdict(result),
            },
        )

        async with self.session_factory() as session:
            case_row = RunCase(
                run_id=run_id,
                case_id=case.id,
                slices_json=case.slices,
                status=CaseStatus.COMPLETED if result.status == "completed" else CaseStatus.FAILED,
                attempts=result.attempts,
                cached=result.cached,
                input_fingerprint=result.input_fingerprint,
                latency_ms=result.latency_ms,
                output_json=result.output,
                metrics_json=result.metrics,
                error_message=result.error_message,
                artifact_path=case_artifact.relative_path,
            )
            session.add(case_row)
            await session.flush()
            session.add(
                Artifact(
                    run_id=run_id,
                    case_row_id=case_row.id,
                    scope="case",
                    name=case.id,
                    path=case_artifact.relative_path,
                    sha256=case_artifact.sha256,
                    byte_size=case_artifact.byte_size,
                    metadata_json={"case_id": case.id},
                )
            )
            await session.execute(
                update(Run)
                .where(Run.id == run_id)
                .values(
                    completed_cases=Run.completed_cases + 1,
                    failed_cases=Run.failed_cases + (1 if result.status == "failed" else 0),
                    cache_hits=Run.cache_hits + (1 if result.cached else 0),
                )
            )
            await session.commit()
        if result.status == "failed":
            logger.warning(
                "Case execution failed run_id=%s case_id=%s attempts=%s error=%s",
                run_id,
                case.id,
                result.attempts,
                result.error_message,
            )

    async def _persist_artifact(
        self,
        *,
        run_id: str,
        scope: str,
        name: str,
        path: str,
        sha256: str,
        byte_size: int,
        metadata: dict[str, Any],
    ) -> None:
        async with self.session_factory() as session:
            session.add(
                Artifact(
                    run_id=run_id,
                    case_row_id=None,
                    scope=scope,
                    name=name,
                    path=path,
                    sha256=sha256,
                    byte_size=byte_size,
                    metadata_json=metadata,
                )
            )
            await session.commit()

    async def _load_cache(self, key: str) -> ExecutionCache | None:
        async with self.session_factory() as session:
            return await session.get(ExecutionCache, key)

    async def _store_cache(
        self,
        *,
        key: str,
        suite_name: str,
        suite_version: str,
        executor_name: str,
        executor_version: str,
        case_id: str,
        input_fingerprint: str,
        output: dict[str, Any],
        metrics: dict[str, float],
    ) -> None:
        async with self.session_factory() as session:
            cache_entry = ExecutionCache(
                key=key,
                suite_name=suite_name,
                suite_version=suite_version,
                executor_name=executor_name,
                executor_version=executor_version,
                case_id=case_id,
                input_fingerprint=input_fingerprint,
                output_json=output,
                metrics_json=metrics,
            )
            try:
                session.add(cache_entry)
                await session.commit()
            except IntegrityError:
                await session.rollback()
                logger.debug(
                    "Cache entry already existed suite=%s executor=%s@%s case_id=%s",
                    suite_name,
                    executor_name,
                    executor_version,
                    case_id,
                )
            except SQLAlchemyError as exc:
                await session.rollback()
                logger.warning(
                    "Failed to persist cache entry suite=%s executor=%s@%s case_id=%s error=%s",
                    suite_name,
                    executor_name,
                    executor_version,
                    case_id,
                    exc,
                )

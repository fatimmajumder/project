from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.hashing import stable_sha256


class RunConfigModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    suite_name: str = Field(min_length=1, max_length=80)
    suite_version: str = Field(min_length=1, max_length=32)
    executor_name: str = Field(min_length=1, max_length=80)
    executor_version: str = Field(min_length=1, max_length=32)
    parameters: dict[str, Any] = Field(default_factory=dict)
    seed: int = Field(default=7, ge=0)
    concurrency: int = Field(default=4, ge=1, le=32)
    max_retries: int = Field(default=2, ge=0, le=10)
    cache_enabled: bool = True

    def fingerprint(self) -> str:
        return stable_sha256(self.model_dump(mode="json"))


class RunCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str | None = Field(default=None, max_length=120)
    suite_name: str = Field(min_length=1, max_length=80)
    suite_version: str | None = Field(default=None, min_length=1, max_length=32)
    executor_name: str = Field(min_length=1, max_length=80)
    executor_version: str = Field(min_length=1, max_length=32)
    parameters: dict[str, Any] = Field(default_factory=dict)
    seed: int = Field(default=7, ge=0)
    concurrency: int = Field(default=4, ge=1, le=32)
    max_retries: int = Field(default=2, ge=0, le=10)
    cache_enabled: bool = True

    def to_config(self, suite_version: str) -> RunConfigModel:
        return RunConfigModel(
            suite_name=self.suite_name,
            suite_version=suite_version,
            executor_name=self.executor_name,
            executor_version=self.executor_version,
            parameters=self.parameters,
            seed=self.seed,
            concurrency=self.concurrency,
            max_retries=self.max_retries,
            cache_enabled=self.cache_enabled,
        )


class RunReplayRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str | None = Field(default=None, max_length=120)


class SuiteResponse(BaseModel):
    name: str
    version: str
    description: str
    primary_metric: str
    executor_name: str
    executor_versions: dict[str, str]
    case_count: int
    dataset_fingerprint: str


class ArtifactResponse(BaseModel):
    name: str
    scope: str
    path: str
    sha256: str
    byte_size: int
    content_type: str
    metadata: dict[str, Any]


class RunCaseResponse(BaseModel):
    case_id: str
    slices: list[str]
    status: str
    attempts: int
    cached: bool
    input_fingerprint: str
    latency_ms: int | None
    output: dict[str, Any] | None
    metrics: dict[str, float]
    error_message: str | None
    artifact_path: str | None


class RunResponse(BaseModel):
    id: str
    label: str | None
    suite_name: str
    suite_version: str
    executor_name: str
    executor_version: str
    primary_metric: str
    status: str
    config: dict[str, Any]
    config_fingerprint: str
    dataset_fingerprint: str
    replay_of_run_id: str | None
    root_run_id: str
    summary: dict[str, Any] | None
    error_message: str | None
    total_cases: int
    completed_cases: int
    failed_cases: int
    cache_hits: int
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    cases: list[RunCaseResponse] = Field(default_factory=list)
    artifacts: list[ArtifactResponse] = Field(default_factory=list)


class MetricDelta(BaseModel):
    metric: str
    baseline: float
    candidate: float
    delta: float


class SliceRegression(BaseModel):
    slice_name: str
    metric: str
    baseline: float
    candidate: float
    delta: float
    count: int
    severity: str


class CaseChange(BaseModel):
    case_id: str
    baseline_score: float
    candidate_score: float
    delta: float
    baseline_status: str
    candidate_status: str


class RunDiffResponse(BaseModel):
    baseline_run_id: str
    candidate_run_id: str
    primary_metric: str
    metric_deltas: list[MetricDelta]
    slice_regressions: list[SliceRegression]
    changed_cases: list[CaseChange]

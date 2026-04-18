from __future__ import annotations

from abc import ABC, abstractmethod
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import orjson

from app.hashing import stable_sha256


@dataclass(frozen=True)
class BenchmarkCase:
    id: str
    input: dict[str, Any]
    expected: dict[str, Any]
    slices: list[str]
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CaseExecutionResult:
    case_id: str
    slices: list[str]
    input_fingerprint: str
    attempts: int
    cached: bool
    status: str
    latency_ms: int
    output: dict[str, Any] | None
    metrics: dict[str, float]
    error_message: str | None = None


class BenchmarkSuite(ABC):
    name: str
    version: str
    description: str
    primary_metric: str
    executor_name: str
    executor_versions: dict[str, str]
    benchmark_file: str

    @property
    def benchmark_path(self) -> Path:
        return Path(__file__).resolve().parent.parent / "benchmarks" / self.benchmark_file

    @property
    def dataset_fingerprint(self) -> str:
        return stable_sha256(self.benchmark_path.read_text(encoding="utf-8"))

    @property
    def cases(self) -> list[BenchmarkCase]:
        payload = orjson.loads(self.benchmark_path.read_bytes())
        return [
            BenchmarkCase(
                id=item["id"],
                input=item["input"],
                expected=item["expected"],
                slices=item["slices"],
                metadata=item.get("metadata", {}),
            )
            for item in payload["cases"]
        ]

    def metadata(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "primary_metric": self.primary_metric,
            "executor_name": self.executor_name,
            "executor_versions": self.executor_versions,
            "case_count": len(self.cases),
            "dataset_fingerprint": self.dataset_fingerprint,
        }

    def validate_executor(self, executor_name: str, executor_version: str) -> None:
        if executor_name != self.executor_name:
            msg = (
                f"{self.name} only supports executor '{self.executor_name}', got '{executor_name}'."
            )
            raise ValueError(msg)
        if executor_version not in self.executor_versions:
            supported = ", ".join(sorted(self.executor_versions))
            msg = (
                f"Unsupported executor version '{executor_version}' for {self.name}. "
                f"Supported: {supported}."
            )
            raise ValueError(msg)

    @abstractmethod
    async def execute_case(
        self,
        executor_version: str,
        case: BenchmarkCase,
        parameters: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, float]]:
        raise NotImplementedError


def aggregate_summary(
    results: list[CaseExecutionResult],
    *,
    primary_metric: str,
) -> dict[str, Any]:
    metric_names = sorted({metric for result in results for metric in result.metrics})
    metrics = {
        name: round(sum(result.metrics.get(name, 0.0) for result in results) / len(results), 4)
        for name in metric_names
        if results
    }
    if results:
        metrics["success_rate"] = round(
            sum(1 for result in results if result.status == "completed") / len(results), 4
        )
        metrics["failure_rate"] = round(
            sum(1 for result in results if result.status == "failed") / len(results), 4
        )

    results_by_slice: dict[str, list[CaseExecutionResult]] = defaultdict(list)
    for result in results:
        for slice_name in result.slices:
            results_by_slice[slice_name].append(result)

    slices: dict[str, dict[str, Any]] = {}
    for slice_name, slice_results in sorted(results_by_slice.items()):
        slices[slice_name] = {
            "count": len(slice_results),
            "metrics": {
                metric_name: round(
                    sum(result.metrics.get(metric_name, 0.0) for result in slice_results)
                    / len(slice_results),
                    4,
                )
                for metric_name in metric_names
            }
            | {
                "success_rate": round(
                    sum(1 for result in slice_results if result.status == "completed")
                    / len(slice_results),
                    4,
                ),
                "failure_rate": round(
                    sum(1 for result in slice_results if result.status == "failed")
                    / len(slice_results),
                    4,
                ),
            },
        }

    return {
        "cases": len(results),
        "succeeded": sum(1 for result in results if result.status == "completed"),
        "failed": sum(1 for result in results if result.status == "failed"),
        "metrics": metrics,
        "primary_metric": primary_metric,
        "primary_score": metrics.get(primary_metric, 0.0),
        "slices": slices,
    }

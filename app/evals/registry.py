from __future__ import annotations

from app.evals.base import BenchmarkSuite
from app.evals.retrieval import RetrievalSuite
from app.evals.safety import SafetySuite
from app.evals.tool_use import ToolUseSuite

_SUITES: dict[str, BenchmarkSuite] = {
    "retrieval_seed": RetrievalSuite(),
    "safety_seed": SafetySuite(),
    "tool_use_seed": ToolUseSuite(),
}


def get_suite(name: str) -> BenchmarkSuite:
    try:
        return _SUITES[name]
    except KeyError as exc:
        available = ", ".join(sorted(_SUITES))
        msg = f"Unknown suite '{name}'. Available suites: {available}."
        raise ValueError(msg) from exc


def list_suites() -> list[dict[str, object]]:
    return [suite.metadata() for suite in _SUITES.values()]

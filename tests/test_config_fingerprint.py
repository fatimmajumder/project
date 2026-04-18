from __future__ import annotations

from app.schemas import RunConfigModel


def test_run_config_fingerprint_is_deterministic() -> None:
    first = RunConfigModel(
        suite_name="tool_use_seed",
        suite_version="2026.04",
        executor_name="tool_router",
        executor_version="1.0.0",
        parameters={"alpha": 1, "nested": {"beta": 2, "gamma": ["x", "y"]}},
        seed=7,
        concurrency=4,
        max_retries=2,
        cache_enabled=True,
    )
    second = RunConfigModel(
        suite_name="tool_use_seed",
        suite_version="2026.04",
        executor_name="tool_router",
        executor_version="1.0.0",
        parameters={"nested": {"gamma": ["x", "y"], "beta": 2}, "alpha": 1},
        seed=7,
        concurrency=4,
        max_retries=2,
        cache_enabled=True,
    )

    assert first.fingerprint() == second.fingerprint()

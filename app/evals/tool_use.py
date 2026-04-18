from __future__ import annotations

import re
from typing import Any, ClassVar

from app.evals.base import BenchmarkCase, BenchmarkSuite

LIMIT_RE = re.compile(r"top (\d+)")
SUMMARY_RE = re.compile(r"summary ['\"]([^'\"]+)['\"]", re.IGNORECASE)
ATTENDEE_RE = re.compile(r"with ([A-Z][a-z]+)")


def normalize_tool_args(args: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value.strip().lower() if isinstance(value, str) else value
        for key, value in args.items()
    }


class ToolUseSuite(BenchmarkSuite):
    name = "tool_use_seed"
    version = "2026.04"
    description = (
        "Seed tool-use benchmark for routing, argument extraction, and multi-argument reliability."
    )
    primary_metric = "exact_call"
    executor_name = "tool_router"
    executor_versions: ClassVar[dict[str, str]] = {
        "1.0.0": "Stable tool router with explicit argument extraction.",
        "1.1.0": "Candidate router that regresses on multi-argument tasks.",
    }
    benchmark_file = "tool_use_seed_v1.json"

    async def execute_case(
        self,
        executor_version: str,
        case: BenchmarkCase,
        parameters: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, float]]:
        request = case.input["request"]
        lowered = request.lower()
        arguments: dict[str, Any] = {}

        if "incident" in lowered and "open" in lowered:
            tool_name = "incident.search"
            if match := LIMIT_RE.search(lowered):
                arguments["limit"] = int(match.group(1))
            arguments["status"] = "open"
        elif "jira" in lowered:
            tool_name = "jira.create"
            arguments["project"] = "platform"
            if match := SUMMARY_RE.search(request):
                arguments["summary"] = match.group(1)
            if "p2" in lowered:
                arguments["priority"] = "P2"
        elif "schedule" in lowered or "follow-up" in lowered:
            tool_name = "calendar.create"
            if match := ATTENDEE_RE.search(request):
                arguments["attendee"] = match.group(1)
            arguments["time"] = "tomorrow 3 pm Eastern"
        elif "email" in lowered:
            tool_name = "gmail.send"
            arguments["audience"] = "execs"
            arguments["attachment"] = "weekly metrics deck"
            if executor_version == "1.0.0" and "finance" in lowered:
                arguments["cc"] = "finance"
        else:
            tool_name = "incident.create"
            arguments["severity"] = "sev2"
            arguments["service"] = "checkout latency"
            if executor_version == "1.0.0":
                arguments["region"] = "us-east"
                arguments["team"] = "payments"

        expected_tool = case.expected["tool_name"]
        expected_args = case.expected["arguments"]
        normalized_actual = normalize_tool_args(arguments)
        normalized_expected = normalize_tool_args(expected_args)

        exact_call = tool_name == expected_tool and normalized_actual == normalized_expected
        metrics = {
            "tool_match": 1.0 if tool_name == expected_tool else 0.0,
            "args_match": 1.0 if normalized_actual == normalized_expected else 0.0,
            "exact_call": 1.0 if exact_call else 0.0,
        }
        output = {"tool_name": tool_name, "arguments": arguments}
        return output, metrics

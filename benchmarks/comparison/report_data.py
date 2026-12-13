"""Shared manifest validation for comparison reporting and telemetry."""

lazy import json
lazy import math
lazy import re
lazy from dataclasses import dataclass
lazy from pathlib import Path
lazy from typing import Any

ARMS = ("snektest", "pytest")
# Oracle and recovery denominators per assignment (see the scoring protocol).
TASKS = {
    "auth": (1, 0),
    "repo": (5, 2),
    "pool": (4, 0),
    "stockroom": (5, 0),
    "lanes": (5, 0),
    "updates": (4, 0),
}
AUDITED = frozenset({"auth", "repo", "pool"})
USAGE_KEYS = {
    "fresh_input_tokens": "input",
    "cache_read_tokens": "cacheRead",
    "cache_write_tokens": "cacheWrite",
    "output_tokens": "output",
    "reasoning_tokens": "reasoning",
    "total_tokens": "totalTokens",
    "estimated_cost_usd": "cost.total",
}
SESSION_METRICS = (
    "elapsed_seconds",
    "assistant_calls",
    "tool_calls",
    "provider_errors",
    "aborted_calls",
)

GUIDANCE_REQUESTS = (
    "skill_read",
    "docs_read",
    "examples_read",
    "docs_cli",
    "examples_cli",
)


@dataclass(frozen=True)
class Job:
    id: str
    task: str
    framework: str
    rep: int


def load_json(path: Path) -> Any:
    return json.loads(path.read_bytes())


def read_jobs(run: Path) -> list[Job]:
    rows = load_json(run / "jobs.json")
    if not isinstance(rows, list) or not rows:
        msg = "jobs.json must contain a nonempty list of assignments"
        raise ValueError(msg)
    jobs: list[Job] = []
    ids: set[str] = set()
    slots: set[tuple[str, int, str]] = set()
    for number, row in enumerate(rows, 1):
        if isinstance(row, dict):
            job, task, framework, rep = (
                row.get(key) for key in ("id", "task", "framework", "rep")
            )
            if (
                isinstance(job, str)
                and re.fullmatch(r"job[0-9]+", job)
                and isinstance(task, str)
                and task in TASKS
                and isinstance(framework, str)
                and framework in ARMS
                and type(rep) is int
                and rep > 0
                and job not in ids
                and (task, rep, framework) not in slots
            ):
                jobs.append(Job(job, task, framework, rep))
                ids.add(job)
                slots.add((task, rep, framework))
                continue
        msg = f"jobs.json row {number}: invalid or duplicate assignment"
        raise ValueError(msg)
    return jobs


def nonnegative(value: object, *, count: bool) -> int | float | None:
    if type(value) is int and value >= 0:
        return value
    if not count and type(value) is float and math.isfinite(value) and value >= 0:
        return value
    return None

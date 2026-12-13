"""Summarize matched Snektest/pytest author assignments without replaying tests."""

lazy import argparse
lazy import json
lazy import re
lazy from collections import Counter, defaultdict
lazy from dataclasses import asdict, dataclass
lazy from hashlib import sha256
lazy from pathlib import Path
lazy from statistics import median
lazy from typing import Any, TypedDict

lazy from benchmarks.comparison.guidance_manifest import fingerprint, validate_guidance
lazy from benchmarks.comparison.report_data import (
    ARMS,
    AUDITED,
    GUIDANCE_REQUESTS,
    SESSION_METRICS,
    TASKS,
    USAGE_KEYS,
    Job,
    load_json,
    nonnegative,
    read_jobs,
)

SECOND_CHECK = 2


class Attempt(TypedDict):
    attempt: int
    status: str
    type_exit_code: int | None
    runtime_exit_code: int | None
    matches_submission: bool


@dataclass(frozen=True)
class Outcome:
    status: str
    oracles: int | None = None
    recovery: int | None = None
    strict_ty: str | None = None
    audit: str | None = None
    cases: int | None = None

    @property
    def usable(self) -> bool:
        return (
            self.status == "scored"
            and self.strict_ty == "pass"
            and self.audit in {"pass", "not_applicable"}
        )


@dataclass(frozen=True)
class Result:
    job: Job
    outcome: Outcome
    attempts: list[Attempt]
    usage: dict[str, int | float]


def optional_bytes(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def read_attempts(work: Path, source: bytes | None) -> list[Attempt]:
    attempts: list[Attempt] = []
    for path in work.glob(".attempt*"):
        if (
            not (number := re.fullmatch(r"\.attempt([1-9][0-9]*)", path.name))
            or not path.is_dir()
        ):
            continue
        snapshot = optional_bytes(path / "source.txt")
        status = optional_bytes(path / "status")
        match = (
            re.fullmatch(rb"([0-9]{1,3})\s+([0-9]{1,3})", status.strip())
            if status is not None
            else None
        )
        ty = runtime = None
        state = "incomplete"
        if match and snapshot is not None:
            ty, runtime = map(int, match.groups())
            state = "fail" if ty or runtime else "pass"
        elif status is not None and not match:
            state = "malformed"
        attempts.append(
            Attempt(
                attempt=int(number[1]),
                status=state,
                type_exit_code=ty,
                runtime_exit_code=runtime,
                matches_submission=snapshot is not None and snapshot == source,
            )
        )
    return sorted(attempts, key=lambda a: a["attempt"])


def digest(data: bytes | None) -> str | None:
    return None if data is None else sha256(data).hexdigest()


def read_outcome(
    run: Path,
    job: Job,
    work: Path,
    source: bytes | None,
    guidance_sha256: str | None,
) -> Outcome:
    try:
        raw = load_json(run / "scores" / f"{job.id}.json")
    except FileNotFoundError:
        return Outcome("missing_score")
    if (
        not isinstance(raw, dict)
        or raw.get("schema_version") != 1
        or any(raw.get(k) != v for k, v in asdict(job).items())
    ):
        msg = f"{job.id}: score identity or schema does not match the manifest"
        raise ValueError(msg)
    status = raw.get("status")
    guidance_matches = raw.get("guidance_sha256") == guidance_sha256
    if not guidance_matches or status == "scorer_error":
        return Outcome("scorer_error" if guidance_matches else "stale_score")
    if status not in ("scored", "runtime_invalid", "missing_submission"):
        msg = f"{job.id}: unknown scorer status"
        raise ValueError(msg)
    config = optional_bytes(work / "pyproject.toml")
    if status == "missing_submission":
        if source is not None and config is not None:
            return Outcome("stale_score")
        return Outcome(status, 0, 0)
    if (
        source is None
        or config is None
        or raw.get("source_sha256") != digest(source)
        or raw.get("config_sha256") != digest(config)
    ):
        return Outcome("stale_score")
    return scored_outcome(job, raw)


def scored_outcome(job: Job, raw: dict[str, Any]) -> Outcome:
    status = raw.get("status")
    cases = raw.get("case_count")
    msg = f"{job.id}: inconsistent replay counts or statuses"
    if (
        raw.get("runtime_valid") is not (status == "scored")
        or type(cases) is not int
        or cases < 0
        or (status == "scored" and cases == 0)
    ):
        raise ValueError(msg)
    oracle_max, recovery_max = TASKS[job.task]
    if (raw.get("possible_score"), raw.get("possible_recovery_score")) != (
        oracle_max,
        recovery_max,
    ):
        raise ValueError(msg)
    ty = raw["strict_ty"]["status"]
    audit = raw["lifecycle_audit"]["status"]
    allowed_audit = ("pass", "fail") if job.task in AUDITED else ("not_applicable",)
    if (
        ty not in ("pass", "diagnostics", "timeout", "tool_error")
        or audit not in allowed_audit
    ):
        raise ValueError(msg)
    if status == "runtime_invalid":
        if raw.get("score") is not None or raw.get("recovery_score") is not None:
            raise ValueError(msg)
        return Outcome(status, 0, 0, ty, audit, cases)
    oracles, recovery = raw.get("score"), raw.get("recovery_score")
    if type(oracles) is not int or not 0 <= oracles <= oracle_max:
        raise ValueError(msg)
    if not recovery_max and recovery is None:
        recovery = 0
    if type(recovery) is not int or not 0 <= recovery <= recovery_max:
        raise ValueError(msg)
    return Outcome("scored", oracles, recovery, ty, audit, cases)


def session_metrics(raw: object) -> dict[str, int | float]:
    if not isinstance(raw, dict) or raw.get("matched_sessions") != 1:
        return {}
    flags = raw.get("flags")
    if raw.get("incomplete") is not False and (
        not isinstance(flags, list)
        or not flags
        or any(flag not in ("missing_usage", "elapsed_unavailable") for flag in flags)
    ):
        return {}
    usage = raw.get("usage", {})
    missing = raw.get("missing_usage", {})
    if not isinstance(usage, dict) or not isinstance(missing, dict):
        return {}
    metrics = {k: raw.get(k) for k in SESSION_METRICS} | {
        k: usage.get(field) for k, field in USAGE_KEYS.items() if not missing.get(field)
    }
    return {
        k: value
        for k, raw_value in metrics.items()
        if (
            value := nonnegative(
                raw_value, count=k not in {"elapsed_seconds", "estimated_cost_usd"}
            )
        )
        is not None
    }


def read_result(
    run: Path, job: Job, raw_usage: object, guidance_sha256: str | None
) -> Result:
    work = run / "work" / job.id
    source = optional_bytes(work / "test_solution.py")
    return Result(
        job,
        read_outcome(run, job, work, source, guidance_sha256),
        read_attempts(work, source),
        session_metrics(raw_usage),
    )


def check_counts(attempts: list[Attempt]) -> Counter[str]:
    first = next((a for a in attempts if a["attempt"] == 1), None)
    second = next((a for a in attempts if a["attempt"] == SECOND_CHECK), None)
    final = attempts[-1] if attempts and attempts[-1]["matches_submission"] else None
    complete = {"pass", "fail"}
    return Counter(
        {
            "completed": sum(a["status"] in complete for a in attempts),
            "incomplete_or_malformed": sum(
                a["status"] not in complete for a in attempts
            ),
            "failed": sum(a["status"] == "fail" for a in attempts),
            "type_failures": sum(
                a["type_exit_code"] not in (None, 0) for a in attempts
            ),
            "runtime_failures": sum(
                a["runtime_exit_code"] not in (None, 0) for a in attempts
            ),
            "first_pass": int(first is not None and first["status"] == "pass"),
            "first_fail": int(first is not None and first["status"] == "fail"),
            "second_completed": int(
                second is not None and second["status"] in complete
            ),
            "voluntary_seconds": int(
                first is not None
                and first["status"] == "pass"
                and second is not None
                and second["status"] in complete
            ),
            "repairs": int(
                first is not None
                and first["status"] == "fail"
                and second is not None
                and second["status"] == "pass"
            ),
            "final_checked_pass": int(final is not None and final["status"] == "pass"),
            "final_checked_fail": int(final is not None and final["status"] == "fail"),
        }
    )


def check_summary(rows: list[Result]) -> dict[str, int]:
    counts = check_counts([])
    for row in rows:
        counts.update(check_counts(row.attempts))
    return dict(counts)


def arm_summary(rows: list[Result]) -> dict[str, Any]:
    outcomes = [r.outcome for r in rows]
    oracles = {
        "caught": sum(o.oracles or 0 for o in outcomes),
        "possible": sum(TASKS[r.job.task][0] for r in rows),
    }
    recovery = {
        "caught": sum(o.recovery or 0 for o in outcomes),
        "possible": sum(TASKS[r.job.task][1] for r in rows),
    }
    return {
        "oracles": oracles,
        "recovery": recovery,
        "all_faults": {k: v + recovery[k] for k, v in oracles.items()},
        "full_sweeps": sum(
            (r.outcome.oracles, r.outcome.recovery) == TASKS[r.job.task] for r in rows
        ),
        "runtime": dict(Counter(o.status for o in outcomes)),
        "strict_ty": dict(Counter(o.strict_ty or "unavailable" for o in outcomes)),
        "audit": dict(Counter(o.audit or "unavailable" for o in outcomes)),
        "case_counts": describe(
            [o.cases for o in outcomes if o.status == "scored" and o.cases is not None]
        ),
        "usable_suites": sum(o.usable for o in outcomes),
        "usable_oracles": sum(o.oracles or 0 for o in outcomes if o.usable),
        "usable_recovery": sum(o.recovery or 0 for o in outcomes if o.usable),
    }


def describe(values: list[int | float]) -> dict[str, int | float | None]:
    return {
        "n": len(values),
        "total": sum(values) if values else None,
        "median": median(values) if values else None,
    }


def directions(deltas: list[int | float]) -> dict[str, int]:
    return {
        "pairs": len(deltas),
        "wins": sum(d > 0 for d in deltas),
        "losses": sum(d < 0 for d in deltas),
        "ties": deltas.count(0),
    }


type Pair = tuple[Result, Result]  # Snektest, then pytest.


def paired_scores(pairs: list[Pair]) -> dict[str, dict[str, int]]:
    oracle_deltas: list[int | float] = []
    recovery_deltas: list[int | float] = []
    combined_deltas: list[int | float] = []
    for snek, pytest in pairs:
        oracles = (snek.outcome.oracles or 0) - (pytest.outcome.oracles or 0)
        recovery = (snek.outcome.recovery or 0) - (pytest.outcome.recovery or 0)
        oracle_deltas.append(oracles)
        combined_deltas.append(oracles + recovery)
        if snek.job.task == "repo":
            recovery_deltas.append(recovery)
    return {
        "oracles": directions(oracle_deltas),
        "recovery": directions(recovery_deltas),
        "all_faults": directions(combined_deltas),
    }


def scope_summary(planned: int, pairs: list[Pair]) -> dict[str, Any]:
    return {
        "planned_pairs": planned,
        "complete_pairs": len(pairs),
        "frameworks": {
            arm: arm_summary([pair[i] for pair in pairs]) for i, arm in enumerate(ARMS)
        },
        "paired": paired_scores(pairs),
        "both_usable_paired": paired_scores(
            [p for p in pairs if all(r.outcome.usable for r in p)]
        ),
    }


def usage_summary(rows: list[Result], pairs: list[Pair]) -> dict[str, Any]:
    framework_rows = {arm: [r for r in rows if r.job.framework == arm] for arm in ARMS}
    result = {}
    for key in (*SESSION_METRICS, *USAGE_KEYS):
        deltas = [
            s.usage[key] - p.usage[key]
            for s, p in pairs
            if key in s.usage and key in p.usage
        ]
        result[key] = {
            "frameworks": {
                arm: describe(
                    [r.usage[key] for r in framework_rows[arm] if key in r.usage]
                )
                | {"planned": len(framework_rows[arm])}
                for arm in ARMS
            },
            "snektest_minus_pytest": describe(deltas)
            | {"min": min(deltas, default=None), "max": max(deltas, default=None)}
            | {
                "higher": sum(d > 0 for d in deltas),
                "lower": sum(d < 0 for d in deltas),
                "ties": deltas.count(0),
            },
        }
    return result


def observed_requests(raw: object, guidance_sha256: str) -> dict[str, int] | None:
    if not isinstance(raw, dict) or raw.get("matched_sessions") != 1:
        return None
    observation = raw.get("guidance_requests")
    if (
        not isinstance(observation, dict)
        or observation.get("sha256") != guidance_sha256
    ):
        return None
    counts = observation.get("counts")
    if not isinstance(counts, dict) or set(counts) != set(GUIDANCE_REQUESTS):
        return None
    result: dict[str, int] = {}
    for key, count in counts.items():
        if not isinstance(key, str) or type(count) is not int or count < 0:
            return None
        result[key] = count
    return result


def comparison(run: Path) -> dict[str, Any]:
    jobs = read_jobs(run)
    guidance = validate_guidance(run)
    guidance_sha256 = None if guidance is None else fingerprint(guidance)
    try:
        usage = load_json(run / "usage.json")
    except FileNotFoundError:
        usage = None
    else:
        if not isinstance(usage, dict):
            msg = "usage.json must be keyed by job ID"
            raise TypeError(msg)
    rows = [
        read_result(
            run, job, usage.get(job.id) if usage is not None else None, guidance_sha256
        )
        for job in jobs
    ]
    slots: dict[tuple[str, int], dict[str, Result]] = defaultdict(dict)
    for row in rows:
        slots[row.job.task, row.job.rep][row.job.framework] = row
    pairs: list[Pair] = []
    assigned_pairs: list[Pair] = []
    incomplete = []
    for (task, rep), slot in sorted(slots.items()):
        if all(arm in slot for arm in ARMS):
            assigned_pairs.append((slot["snektest"], slot["pytest"]))
            if all(row.outcome.oracles is not None for row in slot.values()):
                pairs.append(assigned_pairs[-1])
                continue
        incomplete.append(
            {
                "task": task,
                "rep": rep,
                "frameworks": {
                    arm: slot[arm].outcome.status if arm in slot else "not_assigned"
                    for arm in ARMS
                },
            }
        )
    report: dict[str, Any] = {
        "schema_version": 1,
        "complete": not incomplete,
        "overall": scope_summary(len(slots), pairs),
        "scenarios": {
            task: scope_summary(
                sum(t == task for t, _ in slots),
                [p for p in pairs if p[0].job.task == task],
            )
            for task in TASKS
            if any(t == task for t, _ in slots)
        },
        "incomplete_pairs": incomplete,
        "checks": {
            arm: check_summary([r for r in rows if r.job.framework == arm])
            for arm in ARMS
        },
        "usage": usage_summary(rows, assigned_pairs) if usage is not None else None,
        "jobs": [
            asdict(r.job)
            | {
                "outcome": asdict(r.outcome) | {"usable": r.outcome.usable},
                "checks": r.attempts,
                "usage": r.usage,
            }
            for r in rows
        ],
    }
    if guidance is not None and guidance_sha256 is not None:
        report["guidance"] = {
            "schema_version": guidance["schema_version"],
            "mode": guidance["mode"],
            "classic": guidance["classic"],
            "candidates": guidance["candidates"],
            "sha256": guidance_sha256,
        }
        for row in report["jobs"]:
            record = guidance["jobs"][row["id"]]
            row["guidance"] = {
                "skill_available": record["skill_available"],
                "skill_source": record["skill_source"],
                "sha256": fingerprint(record),
                "observed_tool_requests": observed_requests(
                    usage.get(row["id"]) if usage is not None else None, guidance_sha256
                ),
            }
    return report


def print_scope(name: str, scope: dict[str, Any]) -> None:
    print(
        f"\n{name}: {scope['complete_pairs']}/{scope['planned_pairs']} complete score pairs"
    )
    if not scope["complete_pairs"]:
        return
    for arm, totals in scope["frameworks"].items():
        oracle, recovery, cases = (
            totals[k] for k in ("oracles", "recovery", "case_counts")
        )
        addition = (
            f", recovery {recovery['caught']}/{recovery['possible']}"
            if recovery["possible"]
            else ""
        )
        print(
            f"  {arm:8s} oracles {oracle['caught']}/{oracle['possible']}{addition}; {totals['full_sweeps']} full sweeps; usable {totals['usable_suites']}/{scope['complete_pairs']}; cases {number(cases['median'])} median ({cases['n']} scored suites)"
        )
        print(
            f"           runtime {totals['runtime']}; strict ty {totals['strict_ty']}; audit {totals['audit']}"
        )
    for label, key in (("Matched", "paired"), ("Both usable", "both_usable_paired")):
        results = ", ".join(
            f"{group} {p['wins']}/{p['losses']}/{p['ties']}"
            for group, p in scope[key].items()
            if p["pairs"]
        )
        print(f"  {label} Snektest W/L/T: {results or 'no pairs'}")


def number(value: float | None) -> str:
    if value is None:
        return "n/a"
    return (
        f"{value:,}"
        if isinstance(value, int)
        else f"{value:,.4f}".rstrip("0").rstrip(".")
    )


def print_report(data: dict[str, Any]) -> None:
    if guidance := data.get("guidance"):
        print(f"Guidance: {guidance['mode']} (SHA-256 {guidance['sha256']})")
        for arm, packages in guidance["candidates"].items():
            versions = ", ".join(
                f"{name} {version}" for name, version in packages.items()
            )
            skills = [
                row["guidance"]["skill_source"]
                for row in data["jobs"]
                if row["framework"] == arm
            ]
            source = next((skill for skill in skills if skill), "none")
            print(f"  {arm}: {versions}; staged skill: {source}")
    if not data["complete"]:
        print(
            "PARTIAL: score totals and W/L/T use complete pairs only; no full-run comparison."
        )
        for entry in data["incomplete_pairs"]:
            print(f"  {entry['task']} rep {entry['rep']}: {entry['frameworks']}")
    print_scope("Overall", data["overall"])
    for task, scope in data["scenarios"].items():
        print_scope(task, scope)
    print("\nAuthor checks (all assigned jobs; type/runtime failures can overlap):")
    for arm, counts in data["checks"].items():
        print(
            f"  {arm:8s} {counts.get('completed', 0)} completed, {counts.get('failed', 0)} failed ({counts.get('type_failures', 0)} type, {counts.get('runtime_failures', 0)} runtime), {counts.get('incomplete_or_malformed', 0)} incomplete/malformed"
        )
        print(
            f"           first checks {counts['first_pass']} passed/{counts['first_fail']} failed; {counts['second_completed']} second checks (voluntary: {counts['voluntary_seconds']}, repairs: {counts['repairs']}); checked final submissions {counts['final_checked_pass']} passed/{counts['final_checked_fail']} failed"
        )
    if data["usage"] is None:
        print("\nNo usage.json; author time, tokens and cost are unavailable.")
        return
    print(
        "\nAuthor usage (coverage differs by metric; elapsed is not test runtime, cost is estimated):"
    )
    for key, stats in data["usage"].items():
        arms = "; ".join(
            f"{arm} {number(s['median'])} median, {number(s['total'])} total ({s['n']}/{s['planned']})"
            for arm, s in stats["frameworks"].items()
        )
        d = stats["snektest_minus_pytest"]
        print(
            f"  {key}: {arms}; median paired Δ {number(d['median'])} ({d['n']} pairs)"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "run", type=Path, help="external run directory containing jobs.json"
    )
    parser.add_argument(
        "--json", action="store_true", help="write the report as JSON to stdout"
    )
    args = parser.parse_args()
    try:
        data = comparison(args.run)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    if args.json:
        print(json.dumps(data, indent=2, allow_nan=False))
    else:
        print_report(data)
    return 0 if data["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Score submitted comparison suites by replaying them against seeded faults."""

lazy import argparse
lazy import hashlib
lazy import importlib.util
lazy import json
lazy import math
lazy import os
lazy import re
lazy import shutil
lazy import signal
lazy import subprocess
lazy import sys
lazy import time
lazy import traceback
lazy from concurrent.futures import ThreadPoolExecutor, as_completed
lazy from contextlib import suppress
lazy from dataclasses import dataclass
lazy from functools import cached_property
lazy from pathlib import Path
lazy from tempfile import NamedTemporaryFile, TemporaryDirectory
lazy from typing import TypedDict

lazy from benchmarks.comparison.guidance_manifest import fingerprint, validate_guidance
lazy from benchmarks.interface_design.evaluate import Outcome, audit
lazy from benchmarks.interface_design.prepare import CONFIG, PYTEST, SCENARIOS, TEST
lazy from benchmarks.interface_design.subjects import audited, variants

lazy from .scoring_reports import Record, SourceSites, classify

__all__ = [
    "BASE",
    "CONFIG",
    "PYTEST",
    "PYTHON",
    "SCENARIOS",
    "TASKS",
    "TEST",
    "Trial",
    "atomic_json",
    "audit_run",
    "command",
    "digest",
    "stable_reference",
    "variants",
]

BASE = Path(__file__).resolve().parent
CHECKOUT = Path(__file__).resolve().parents[2]
PYTHON = sys.executable
TASKS = ("auth", "repo", "pool", "stockroom", "lanes", "updates")
FRAMEWORKS = ("pytest", "snektest")
AUDIT_TASKS = ("auth", "repo", "pool")
SEED = 493817
SCHEMA_VERSION = 1
MAX_OUTPUT = 4 * 1024 * 1024
DEFAULT_TIMEOUT = 12.0
DEFAULT_ISOLATION = 32.0
MIN_ISOLATION_TIME = 0.1


class Job(TypedDict):
    id: str
    task: str
    framework: str
    rep: int


@dataclass(frozen=True)
class Limits:
    reference_timeout: float
    mutant_timeout: float
    isolation_budget: float


def digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def atomic_json(path: Path, data: Record, *, replace: bool = False) -> None:
    """Publish a complete file; an existing name requires explicit replacement."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(
        dir=path.parent, prefix=f".{path.stem}-", delete=False
    ) as out:
        temporary = Path(out.name)
        try:
            out.write((json.dumps(data, indent=2, allow_nan=False) + "\n").encode())
            out.close()
            if replace:
                temporary.replace(path)
            else:
                path.hardlink_to(temporary)
        finally:
            temporary.unlink(missing_ok=True)


def read_output(path: Path) -> tuple[str, bool]:
    try:
        with path.open("rb") as stream:
            data = stream.read(MAX_OUTPUT + 1)
    except FileNotFoundError:
        return "", False
    return data[:MAX_OUTPUT].decode("utf-8", errors="replace"), len(data) > MAX_OUTPUT


def command(folder: Path, argv: list[str], timeout: float) -> Record:
    """Use a wall deadline for both frameworks, including import and cleanup."""
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("PYTHON", "PYTEST", "TY_", "SNEKTEST", "HEAD2HEAD_"))
    }
    env.update(
        {
            "PYTHONPATH": str(CHECKOUT),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
            "RAYON_NUM_THREADS": "2",
            "HEAD2HEAD_PYTEST_REPORT": str(folder / ".pytest-result.json"),
            "XDG_CACHE_HOME": str(folder / ".cache"),
            "TMPDIR": str(folder),
        }
    )
    started = time.monotonic()
    timed_out = False
    with (
        (folder / ".stdout").open("wb") as stdout,
        (folder / ".stderr").open("wb") as stderr,
        subprocess.Popen(  # noqa: S603 -- pass argv directly, with no shell
            argv,
            cwd=folder,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=stdout,
            stderr=stderr,
            start_new_session=True,
        ) as child,
    ):
        try:
            code = child.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            with suppress(ProcessLookupError):
                os.killpg(child.pid, signal.SIGKILL)
            code = child.wait()
    stdout_text, stdout_cut = read_output(folder / ".stdout")
    stderr_text, stderr_cut = read_output(folder / ".stderr")
    return {
        "argv": argv,
        "exit_code": code,
        "timed_out": timed_out,
        "wall_seconds": round(time.monotonic() - started, 5),
        "deadline_seconds": timeout,
        "stdout": stdout_text,
        "stderr": stderr_text,
        "truncated": {"stdout": stdout_cut, "stderr": stderr_cut},
    }


def ty_executable() -> str:
    ty = shutil.which("ty")
    if ty is None:
        msg = "ty is not on PATH; use the repository's locked uv environment"
        raise RuntimeError(msg)
    return ty


@dataclass(frozen=True)
class Trial:
    """Run one reviewed suite against independently seeded subjects."""

    scratch: Path
    framework: str
    config: bytes
    source: bytes
    original: str
    reference_timeout: float = DEFAULT_TIMEOUT
    mutant_timeout: float = DEFAULT_TIMEOUT
    isolation_budget: float = DEFAULT_ISOLATION

    @cached_property
    def sites(self) -> SourceSites:
        return SourceSites(self.source)

    def seed(self, folder: Path, subject: str) -> None:
        (folder / "pyproject.toml").write_bytes(self.config)
        (folder / TEST).write_bytes(self.source)
        (folder / "subject.py").write_text(subject, encoding="utf-8")

    def observe(
        self,
        subject: str,
        selector: str = TEST,
        *,
        timeout: float | None = None,
        collect: bool = False,
    ) -> Record:
        with TemporaryDirectory(prefix="run-", dir=self.scratch) as root:
            folder = Path(root)
            self.seed(folder, subject)
            is_pytest = self.framework == "pytest"
            cli = (
                [
                    "pytest",
                    "-q",
                    "-p",
                    "pytest_asyncio.plugin",
                    "-p",
                    "benchmarks.comparison.score_pytest",
                    "-p",
                    "no:cacheprovider",
                    "--tb=long",
                ]
                if is_pytest
                else ["snektest", "--json-output"]
            )
            argv = [
                str(PYTHON),
                "-m",
                *cli,
                *(["--collect-only"] if collect else []),
                selector,
            ]
            proc = command(
                folder,
                argv,
                self.reference_timeout if timeout is None else timeout,
            )
            if is_pytest:
                raw, report_cut = read_output(folder / ".pytest-result.json")
            else:
                raw, report_cut = proc["stdout"], proc["truncated"]["stdout"]
            hits, hits_cut = read_output(folder / "hits")
            events, events_cut = read_output(folder / "events")
            hit_lines = hits.splitlines()
            reached = bool(hit_lines) and set(hit_lines) == {"1"} and not hits_cut
            result: Record = {
                "requested": selector,
                "status": "invalid",
                "reason": "unclassified",
                "selectors": [],
                "cases": [],
                "events": events.splitlines(),
                "events_truncated": events_cut,
                "reached": reached,
                "hit_count": len(hit_lines) if reached else 0,
                "hit_log_valid": (not hits or reached),
                "hit_log_truncated": hits_cut,
                "command": proc,
                "report": None,
            }
            if hits and not reached:
                result["unrecognized_hit_log"] = hits
            try:
                report = json.loads(raw) if raw and not report_cut else None
            except ValueError, RecursionError:
                report = None
            result["report"] = report
            if report is None and is_pytest:
                result["unparsed_report"] = raw
            if report is not None and not is_pytest:
                # The parsed report is the structured stdout; avoid duplication.
                del proc["stdout"]
            classify(result, report, self.sites, pytest=is_pytest, collect=collect)
            return result

    def strict_typecheck(self) -> Record:
        with TemporaryDirectory(prefix="ty-", dir=self.scratch) as root:
            folder = Path(root)
            self.seed(folder, self.original)
            proc = command(
                folder,
                [
                    ty_executable(),
                    "check",
                    "--config-file",
                    str(BASE / "score-strict.ty.toml"),
                    "--python",
                    str(PYTHON),
                    "--extra-search-path",
                    str(CHECKOUT),
                    "--output-format",
                    "concise",
                    TEST,
                ],
                self.reference_timeout,
            )
            status = (
                "timeout"
                if proc["timed_out"]
                else {0: "pass", 1: "diagnostics"}.get(proc["exit_code"], "tool_error")
            )
            return {"status": status, "command": proc}

    def probe(self, mutant: str, clean_selectors: list[str]) -> Record:  # noqa: C901, PLR0911 -- ordered evidence gates, then isolated replay
        observed = self.observe(mutant, timeout=self.mutant_timeout)
        status = observed["status"]
        candidates = [
            c["selector"] for c in observed["cases"] if c["status"] == "assertion"
        ]
        result: Record = {
            "signal": status,
            "reason": observed["reason"],
            "full": observed,
            "reached": observed["reached"],
            "candidates": candidates,
            "witness": None,
            "isolations": [],
            "subject_sha256": digest(mutant.encode()),
        }
        if status in {"invalid", "timeout", "incidental", "skipped"}:
            return result
        if set(observed["selectors"]) != set(clean_selectors):
            result.update(signal="invalid", reason="mutant_selector_set_changed")
            return result
        if not observed["hit_log_valid"]:
            result.update(signal="invalid", reason="invalid_hit_log")
            return result
        if not observed["reached"]:
            result.update(signal="unreached", reason="no_fault_marker")
            return result
        if status == "pass":
            result.update(signal="survived", reason="reached_without_failure")
            return result

        deadline = time.monotonic() + self.isolation_budget
        for selector in candidates:
            remaining = deadline - time.monotonic()
            if remaining <= MIN_ISOLATION_TIME:
                result.update(
                    signal="isolation_budget", reason="more_assertion_candidates_remain"
                )
                return result
            control = self.observe(
                self.original, selector, timeout=min(remaining, self.mutant_timeout)
            )
            replay: Record = {
                "selector": selector,
                "reference": control,
                "mutant": None,
            }
            result["isolations"].append(replay)
            if (
                control["status"] != "pass"
                or control["selectors"] != [selector]
                or control["reached"]
                or not control["hit_log_valid"]
            ):
                replay["reason"] = "isolated_original_not_clean"
                continue
            remaining = deadline - time.monotonic()
            if remaining <= MIN_ISOLATION_TIME:
                result.update(
                    signal="isolation_budget", reason="mutant_isolation_not_run"
                )
                return result
            changed = self.observe(
                mutant, selector, timeout=min(remaining, self.mutant_timeout)
            )
            replay["mutant"] = changed
            if (
                changed["status"] == "assertion"
                and changed["selectors"] == [selector]
                and changed["reached"]
            ):
                replay["reason"] = "isolated_reached_assertion"
                result.update(
                    signal="assertion", reason=replay["reason"], witness=selector
                )
                return result
            replay["reason"] = "isolated_mutant_not_a_reached_assertion"
        result.update(
            signal="not_reproduced", reason="no_candidate_met_isolation_requirements"
        )
        return result


def stable_reference(first: Record, second: Record) -> tuple[bool, str]:
    if first["status"] != "pass":
        return False, f"first_reference_{first['status']}"
    if second["status"] != "pass":
        return False, f"second_reference_{second['status']}"
    if first["selectors"] != second["selectors"]:
        return False, "reference_selectors_changed"
    if any(run["reached"] or not run["hit_log_valid"] for run in (first, second)):
        return False, "unexpected_reference_hit_log"
    return True, "two_clean_runs_with_identical_selectors"


def audit_run(task: str, trial: Trial, selectors: list[str], *, stable: bool) -> Record:
    if task not in AUDIT_TASKS:
        return {"status": "not_applicable"}
    trace = trial.observe(audited(task))
    matches = trace["selectors"] == selectors
    protocol = not trace["events_truncated"] and audit(
        task,
        Outcome(trace["status"], trace["selectors"], trace["events"]),
    )
    passed = stable and matches and protocol
    return {
        "status": "pass" if passed else "fail",
        "selectors_match": matches,
        "protocol_passed": protocol,
        "reference_stable": stable,
        "run": trace,
    }


def check_history(workspace: Path, submitted: bytes | None) -> Record:
    attempts: list[Record] = []
    numbered = sorted(
        (int(match[1]), item)
        for item in workspace.glob(".attempt*")
        if (match := re.fullmatch(r"\.attempt([1-9][0-9]*)", item.name))
    )
    for number, item in numbered:
        row: Record = {"attempt": number, "status": "incomplete"}
        attempts.append(row)
        try:
            frozen = (item / "source.txt").read_bytes()
            raw, cut = read_output(item / "status")
            types, ty_cut = read_output(item / "types")
            run, run_cut = read_output(item / "run")
        except OSError as error:
            row["error"] = str(error)
            continue
        row.update(
            source_sha256=digest(frozen),
            matches_submission=(frozen == submitted),
            raw_status=raw.strip(),
            types=types,
            run=run,
            truncated={"types": ty_cut, "run": run_cut},
        )
        match = re.fullmatch(r"(\d{1,3})\s+(\d{1,3})", raw.strip()) if not cut else None
        if match:
            ty_code, run_code = map(int, match.groups())
            row.update(
                status="pass" if ty_code == run_code == 0 else "fail",
                type_exit_code=ty_code,
                runtime_exit_code=run_code,
            )
        elif raw:
            row.update(status="malformed")
    first = next((row for row in attempts if row["attempt"] == 1), None)
    last = attempts[-1] if attempts else None
    matching = [
        row
        for row in attempts
        if row.get("matches_submission") and row["status"] in {"pass", "fail"}
    ]
    return {
        "attempt_count": len(attempts),
        "attempts": attempts,
        "first": first,
        "last": last,
        "latest_matching_attempt": matching[-1]["attempt"] if matching else None,
        "final_submission_checked": bool(
            last
            and last.get("matches_submission")
            and last["status"] in {"pass", "fail"}
        ),
    }


def score_job(job: Job, workspace: Path, scratch: Path, limits: Limits) -> Record:
    task = job["task"]
    result: Record = {
        "schema_version": SCHEMA_VERSION,
        "seed": SEED,
        **job,
        "status": "missing_submission",
        "reason": "test_or_config_missing",
        "runtime_valid": False,
        "case_count": None,
        "score": None,
        "recovery_score": None,
        "faults": {"oracles": {}, "recovery": {}},
    }
    test_path = workspace / TEST
    config_path = workspace / "pyproject.toml"
    submitted = test_path.read_bytes() if test_path.is_file() else None
    result["check"] = check_history(workspace, submitted)
    if submitted is None or not config_path.is_file():
        result["missing_files"] = [
            p.name for p in (test_path, config_path) if not p.is_file()
        ]
        return result
    config = config_path.read_bytes()
    subjects = variants(task, "oracles")
    original = subjects.pop("reference")
    recovery = variants(task, "recovery") if task == "repo" else {}
    recovery.pop("reference", None)
    result.update(
        source_sha256=digest(submitted),
        config_sha256=digest(config),
        original_sha256=digest(original.encode()),
        source_lines=len(submitted.splitlines()),
        possible_score=len(subjects),
        possible_recovery_score=len(recovery),
    )
    with TemporaryDirectory(prefix=f"{job['id']}-", dir=scratch) as tmp:
        trial = Trial(
            Path(tmp),
            job["framework"],
            config,
            submitted,
            original,
            limits.reference_timeout,
            limits.mutant_timeout,
            limits.isolation_budget,
        )
        first = trial.observe(original)
        second = trial.observe(original)
        stable, reason = stable_reference(first, second)
        result.update(
            status="scored" if stable else "runtime_invalid",
            reason=reason,
            runtime_valid=stable,
            case_count=len(first["selectors"]),
            reference={"first": first, "second": second, "stable": stable},
            lifecycle_audit=audit_run(task, trial, first["selectors"], stable=stable),
            strict_ty=trial.strict_typecheck(),
        )
        if stable:
            for group, programs in (("oracles", subjects), ("recovery", recovery)):
                result["faults"][group] = {
                    name: trial.probe(src, first["selectors"])
                    for name, src in programs.items()
                }
            result["score"] = sum(
                f["witness"] is not None for f in result["faults"]["oracles"].values()
            )
            result["recovery_score"] = (
                sum(
                    f["witness"] is not None
                    for f in result["faults"]["recovery"].values()
                )
                if recovery
                else None
            )
    return result


def load_jobs(root: Path, ids: list[str]) -> list[Job]:
    plan = json.loads((root / "jobs.json").read_bytes())
    if not isinstance(plan, list) or not plan:
        msg = "jobs.json must contain a nonempty list"
        raise ValueError(msg)
    jobs: dict[str, Job] = {}
    for job in plan:
        jid, task, framework, rep = (
            job[key] for key in ("id", "task", "framework", "rep")
        )
        if (
            not isinstance(jid, str)
            or not re.fullmatch(r"job[0-9]+", jid)
            or jid in jobs
        ):
            msg = f"invalid or repeated job ID: {jid!r}"
            raise ValueError(msg)
        if (
            task not in TASKS
            or framework not in FRAMEWORKS
            or type(rep) is not int
            or rep < 1
        ):
            msg = f"invalid job row: {job!r}"
            raise ValueError(msg)
        jobs[jid] = {"id": jid, "task": task, "framework": framework, "rep": rep}
    if len(set(ids)) != len(ids):
        msg = "duplicate requested job IDs"
        raise ValueError(msg)
    if missing := set(ids).difference(jobs):
        msg = f"unknown job IDs: {', '.join(sorted(missing))}"
        raise ValueError(msg)
    return [jobs[jid] for jid in ids] if ids else list(jobs.values())


def run_job(  # noqa: PLR0913 - explicit replay and output settings
    job: Job,
    root: Path,
    scratch: Path,
    limits: Limits,
    *,
    replace: bool,
    guidance_sha256: str | None = None,
) -> Record:
    try:
        result = score_job(job, root / "work" / job["id"], scratch, limits)
    except Exception:
        result = {
            "schema_version": SCHEMA_VERSION,
            "seed": SEED,
            **job,
            "status": "scorer_error",
            "reason": "exception_in_replay",
            "score": None,
            "traceback": traceback.format_exc(),
        }
    if guidance_sha256 is not None:
        result["guidance_sha256"] = guidance_sha256
    atomic_json(root / "scores" / (job["id"] + ".json"), result, replace=replace)
    return result


def ensure_outputs(root: Path, jobs: list[Job], *, replace: bool) -> None:
    scores = root / "scores"
    if scores.is_symlink() or (scores.exists() and not scores.is_dir()):
        msg = f"expected an ordinary scores directory: {scores}"
        raise ValueError(msg)
    for job in jobs:
        path = scores / (job["id"] + ".json")
        if path.is_symlink() or (path.exists() and (not replace or not path.is_file())):
            msg = (
                f"refusing to overwrite {path}; use --replace for existing score files"
            )
            raise ValueError(msg)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", metavar="RUN", type=Path, help="external run directory")
    parser.add_argument(
        "ids", metavar="JOB_ID", nargs="*", help="default: all jobs in jobs.json"
    )
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--reference-timeout", type=float, default=DEFAULT_TIMEOUT)
    parser.add_argument("--mutant-timeout", type=float, default=DEFAULT_TIMEOUT)
    parser.add_argument("--isolation-budget", type=float, default=DEFAULT_ISOLATION)
    parser.add_argument(
        "--replace", action="store_true", help="replace existing selected scores"
    )
    opt = parser.parse_intermixed_args()
    limits = Limits(opt.reference_timeout, opt.mutant_timeout, opt.isolation_budget)
    if opt.workers < 1 or not all(
        math.isfinite(v) and v > 0
        for v in (
            limits.reference_timeout,
            limits.mutant_timeout,
            limits.isolation_budget,
        )
    ):
        parser.error("workers, timeouts and budget must be positive (and finite)")
    root = opt.run.resolve()
    if root.is_relative_to(CHECKOUT):
        parser.error("RUN must be outside the source checkout")
    try:
        jobs = load_jobs(root, opt.ids)
        guidance = validate_guidance(root)
        guidance_sha256 = None if guidance is None else fingerprint(guidance)
        ensure_outputs(root, jobs, replace=opt.replace)
        ty_executable()
    except (OSError, KeyError, TypeError, ValueError, RuntimeError) as error:
        parser.error(str(error))
    if any(job["framework"] == "pytest" for job in jobs) and not all(
        importlib.util.find_spec(name) for name in ("pytest", "pytest_asyncio")
    ):
        parser.error(
            "pytest jobs require uv run --locked --with pytest==9.2.0 --with pytest-asyncio==1.5.0"
        )

    failed = False
    with (
        TemporaryDirectory(prefix=".score-runs-", dir=root) as scratch,
        ThreadPoolExecutor(max_workers=opt.workers) as pool,
    ):
        pending = {
            pool.submit(
                run_job,
                job,
                root,
                Path(scratch),
                limits,
                replace=opt.replace,
                guidance_sha256=guidance_sha256,
            ): job["id"]
            for job in jobs
        }
        for future in as_completed(pending):
            try:
                result = future.result()
            except (OSError, ValueError) as error:
                print(
                    f"{pending[future]}: could not write score: {error}",
                    file=sys.stderr,
                )
                failed = True
                continue
            status = result["status"]
            print(
                f"{result['id']}: {status}; cases={result.get('case_count')} score={result['score']} ({result['reason']})",
                flush=True,
            )
            failed |= status in {"scorer_error", "missing_submission"}
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())

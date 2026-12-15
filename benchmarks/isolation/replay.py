"""Replay the downstream isolation study in a disposable Linux workspace."""

# ruff: noqa: INP001 -- standalone replay, not an importable package

from __future__ import annotations

lazy import argparse
lazy import ctypes
lazy import importlib.metadata
lazy import json
lazy import os
lazy import shlex
lazy import shutil
lazy import signal
lazy import sqlite3
lazy import subprocess
lazy import sys
lazy import sysconfig
lazy import tempfile
lazy from contextlib import closing, suppress
lazy from pathlib import Path
lazy from time import monotonic, sleep
lazy from typing import Any, Literal

type Document = dict[str, Any]
type ExpectCancellation = Literal["original", "fixed"]

SOURCE = Path(__file__).resolve().parent
PYTHON = Path(
    sys.executable
).absolute()  # Keep the venv spelling, not its symlink target.
MODULE = ["-m", "snektest"]
CLI = [str(PYTHON), "-I", "-B", *MODULE, "--no-cache", "--timeout", "3"]
PASS = "passed"  # noqa: S105 -- CLI JSON status, not a password
FAIL = "failed"
ERROR = "error"
CANCELLED = "CancelledError"
EXPLICIT = "explicit case exception, not external cancellation"
INTERRUPTED_EXIT = 2
MAX_TRACE_BYTES = 8192
PR_SET_CHILD_SUBREAPER = 36


def need(ok: bool, message: object) -> None:  # noqa: FBT001 -- assertion-shaped helper
    if not ok:
        raise RuntimeError(message)


def subreaper() -> None:
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0) != 0:
        msg = "could not enable Linux child subreaper"
        raise OSError(ctypes.get_errno(), msg)


def private_env(work: Path) -> dict[str, str]:
    toolchain = os.environ.get("UV_CACHE_DIR")
    need(bool(toolchain), 'export UV_CACHE_DIR="$(uv cache dir)" before running')
    env = {
        "PATH": f"{PYTHON.parent}:/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
        "UV_CACHE_DIR": str(toolchain),
        "ISOLATION_WORK": str(work),
    }
    for key, leaf in [("HOME", "home"), ("XDG_CACHE_HOME", "cache"), ("TMPDIR", "tmp")]:
        directory = work / leaf
        directory.mkdir(mode=0o700, exist_ok=True)
        env[key] = str(directory)
    return env


def group_empty(group: int, timeout: float) -> bool:
    end = monotonic() + timeout
    while True:
        try:
            # After the leader is reaped, only descendants adopted by this
            # harness can be children here. The tracker exits after pipe EOF.
            pid, _ = os.waitpid(-group, os.WNOHANG)
        except ChildProcessError:
            # Neither a child leader nor an adopted descendant is still ours.
            # Never signal a bare numeric PGID after losing ownership.
            return True
        if pid == 0:
            if monotonic() >= end:
                return False
            sleep(0.01)


def kill_owned_group(group: int) -> None:
    # A non-reaping wait distinguishes an owned live or zombie group member
    # from a reused numeric PGID, even if an interrupt hit the leader's wait.
    try:
        _ = os.waitid(os.P_PGID, group, os.WEXITED | os.WNOHANG | os.WNOWAIT)
    except ChildProcessError:
        return
    with suppress(ProcessLookupError):
        os.killpg(group, signal.SIGKILL)


def launch(args: list[str], work: Path, raw: Path) -> int:
    with raw.with_suffix(".argv").open("w") as command:
        command.write(f"cd {shlex.quote(str(work))}\n{shlex.join(args)}\n")
    with raw.open("wb") as stdout, raw.with_suffix(".stderr").open("wb") as stderr:
        child = subprocess.Popen(  # noqa: S603 -- exact interpreter and validated arguments
            args,
            cwd=work,
            env=private_env(work),
            start_new_session=True,
            stdout=stdout,
            stderr=stderr,
        )
        try:
            code = child.wait(timeout=15)
        finally:
            # After the leader exits, allow the adopted tracker to exit on EOF.
            if child.returncode is None or not group_empty(child.pid, 1):
                kill_owned_group(child.pid)
                _ = child.wait(timeout=2)
                need(group_empty(child.pid, 2), f"could not reap group: {raw}")
                raw.with_suffix(".cleanup").write_text("forced private group cleanup\n")
                msg = f"command needed forced cleanup: {raw}"
                raise RuntimeError(msg)
        return code


def populate(work: Path) -> None:
    work.mkdir(mode=0o700)
    (work / "pyproject.toml").write_text("[tool.snektest]\n")
    (work / "catalog.txt").write_text("current")
    (work / "archive").mkdir(mode=0o700)
    (work / "archive/catalog.txt").write_text("archived")
    with closing(sqlite3.connect(work / "orders.sqlite3")) as db, db:
        _ = db.execute("CREATE TABLE orders (id INTEGER PRIMARY KEY)")


def observation_rows(output: str) -> list[Document]:
    rows = []
    for line in output.splitlines():
        if line.startswith("OBS "):
            need(len(line) <= MAX_TRACE_BYTES, "oversized observation row")
            row = json.loads(line.removeprefix("OBS "))
            need(isinstance(row, dict), "observation must be a JSON object")
            rows.append(row)
    return rows


def observations(test: Document) -> list[Document]:
    return observation_rows(test.get("captured_output") or "")


class Matrix:
    def __init__(
        self, base: Path, chosen: set[str], expect: ExpectCancellation
    ) -> None:
        self.base = base
        self.chosen = chosen
        self.expect = expect
        self.summary: dict[str, dict[str, object]] = {}
        self.cases = base / "cases"
        self.cases.mkdir(mode=0o700)
        for name in ("state", "managed", "resources", "cancellation"):
            module = f"test_{name}.py"
            shutil.copyfile(SOURCE / f"{module}.txt", self.cases / module)

    def select(self, file: str, *tests: str) -> list[str]:
        return [f"{self.cases / f'test_{file}.py'}::test_{name}" for name in tests]

    def record(self, name: str, entry: dict[str, object]) -> None:
        self.summary[name] = entry
        (self.base / "summary.json").write_text(
            json.dumps(self.summary, indent=2) + "\n"
        )

    def enabled(self, name: str) -> bool:
        return not self.chosen or name in self.chosen

    def scenario(  # noqa: PLR0913 -- replay options are explicit at the call site
        self,
        name: str,
        selectors: list[str],
        expected: list[str] | Literal["interrupted"],
        *,
        workers: int = 0,
        reverse: bool = False,
        workspace: Path | None = None,
    ) -> Document:
        output = self.base / name
        output.mkdir(mode=0o700)
        work = workspace or output / "work"
        if workspace is None:
            populate(work)
        flags = (["--workers", str(workers)] if workers else []) + (
            ["--reverse"] if reverse else []
        )
        selected = selectors[::-1] if reverse else selectors
        preview_path = output / "collect.json"
        code = launch(
            CLI + flags + ["--collect-only", "--json-output"] + selectors,
            work,
            preview_path,
        )
        need(code == 0, f"collection failed: {preview_path}")
        preview = json.loads(preview_path.read_text())
        need(
            preview["kind"] == "collection"
            and [t["name"] for t in preview["tests"]] == selected,
            (preview_path, selected),
        )
        raw = output / "run.json"
        code = launch(CLI + flags + ["--json-output"] + selectors, work, raw)
        run = json.loads(raw.read_text())
        if expected == "interrupted":
            need(
                code == INTERRUPTED_EXIT
                and run["kind"] == "error"
                and run["error"]["category"] == "interrupted"
                and run["error"]["type"] == CANCELLED
                and run["error"]["message"] == EXPLICIT,
                f"expected original interruption: {raw}",
            )
            self.record(
                name, {"code": code, "workspace": str(work), "error": run["error"]}
            )
            print(f"{name}: interrupted", flush=True)
            return run
        need(
            run["kind"] == "test_run" and run["exit_code"] == code and code in {0, 1},
            f"expected completed run with {expected}: {raw}",
        )
        need([t["name"] for t in run["tests"]] == selected, raw)
        need(
            all(
                run[key] == 0
                for key in [
                    "fixture_teardown_failed",
                    "run_teardown_failed",
                    "session_teardown_failed",
                ]
            ),
            raw,
        )
        got = [t["status"] for t in run["tests"]]
        need(got == expected, (str(raw), expected, got))
        need(code == int(any(t != PASS for t in expected)), raw)
        self.record(
            name,
            {
                "code": code,
                "workspace": str(work),
                "cases": [
                    {
                        "selector": t["name"].split("::", 1)[1],
                        "status": t["status"],
                        "observations": observations(t),
                    }
                    for t in run["tests"]
                ],
            },
        )
        print(f"{name}: {', '.join(got)}", flush=True)
        return run

    def pair(  # noqa: PLR0913, PLR0917 -- columns of the replay matrix
        self,
        label: str,
        module: str,
        producer: str,
        victim: str,
        outcome: list[str],
        fixed: str,
        fixed_status: str,
    ) -> None:
        targets = self.select(module, producer, victim)
        self.scenario(f"{label}-alone", targets[1:], [PASS])
        for workers in [0, 1]:
            run = self.scenario(
                f"{label}-{'worker' if workers else 'local'}",
                targets,
                outcome,
                workers=workers,
            )
            seen = [observations(t)[0] for t in run["tests"]]
            need(seen[0]["pid"] == seen[1]["pid"], (label, workers, seen))
            if label == "task":
                error = run["tests"][0]["exception"]
                need(
                    seen[1]["stream"] == "closed"
                    and "leaked 1 pending task" in error["message"]
                    and any("isolation-stream" in note for note in error["notes"]),
                    error,
                )
            if label == "thread":
                need(
                    seen[1]["prior_thread_alive"]
                    and "leaked non-daemon thread"
                    in run["tests"][0]["exception"]["message"]
                    and "joined" in run["session_teardown_output"],
                    run,
                )
            if label == "child":
                need(
                    seen[0]["child"] == seen[1]["prior_child"]
                    and seen[1]["response"] == "L"
                    and any(
                        row.get("reaped_child") == seen[0]["child"]
                        and row.get("returncode") == 0
                        for row in observation_rows(run["session_teardown_output"])
                    ),
                    run,
                )
            control = self.scenario(
                f"{label}-fixed-{'worker' if workers else 'local'}",
                self.select(module, fixed, victim),
                [fixed_status, PASS],
                workers=workers,
            )
            body, later = control["tests"]
            if label == "child":
                started = observations(body)[0]
                need(
                    started["ready"] == "R"
                    and any(
                        row.get("reaped_child") == started["child"]
                        and row.get("returncode") == 0
                        for row in observation_rows(body["fixture_teardown_output"])
                    )
                    and observations(later)[0]["prior_child"] is None,
                    body,
                )
            if label == "context":
                need(
                    observations(body)[0]
                    == {
                        "pid": observations(later)[0]["pid"],
                        "child": "child",
                        "caller": "test",
                        "fixture": "fixture",
                    }
                    and any(
                        row.get("finishing_fixture_request") == "fixture"
                        for row in observation_rows(body["fixture_teardown_output"])
                    ),
                    body,
                )


def replay(matrix: Matrix) -> None:
    # Reverse the input [victim, producer], producing failing producer -> victim.
    selectors = matrix.select("state", "env_victim", "env_producer")
    matrix.scenario("reverse-json", selectors, [PASS, FAIL], reverse=True)
    folder = matrix.base / "reverse-replay"
    folder.mkdir(mode=0o700)
    work = folder / "work"
    populate(work)
    raw = folder / "reverse.txt"
    code = launch([*CLI, "--reverse", *selectors], work, raw)
    need(code == 1, raw)
    lines = [
        line.strip().removeprefix("Replay order: ")
        for line in raw.read_text().splitlines()
        if line.strip().startswith("Replay order: ")
    ]
    need(len(lines) == 1, raw)
    # Parse and validate the printed invocation, never evaluate it as shell code.
    # Bind the generic launcher to the exact interpreter used by the matrix.
    replay_args = shlex.split(lines[0])
    need(
        replay_args
        == [
            "python",
            *MODULE,
            "--timeout",
            "3.0",
            "--no-cache",
            "--reverse",
            *selectors,
        ],
        f"unexpected Replay order invocation: {raw}",
    )
    out = folder / "replay.txt"
    need(
        launch([str(PYTHON), "-I", "-B", *replay_args[1:]], work, out) == 1
        and "'redacted' != 'full'" in out.read_text(),
        out,
    )


def trace_rows(work: Path) -> list[Document]:
    with (work / "cancellation.trace").open("rb") as trace:
        data = trace.read(MAX_TRACE_BYTES + 1)
    need(len(data) <= MAX_TRACE_BYTES, "oversized cancellation trace")
    return observation_rows(data.decode("utf-8"))


def same_task(rows: list[Document]) -> bool:
    return len({(row["pid"], row["task"]) for row in rows}) == 1


def check_explicit(result: Document) -> None:
    error = result["exception"]
    need(error["type"] == CANCELLED and error["message"] == EXPLICIT, error)


def poisoned_cancellation(
    matrix: Matrix, name: str, selected: list[str], workers: int
) -> None:
    states: list[str] | Literal["interrupted"] = [PASS, FAIL, PASS]
    if matrix.expect == "original":
        states = [PASS, ERROR, PASS] if workers else "interrupted"
    run = matrix.scenario(name, selected, states, workers=workers)
    rows = trace_rows(matrix.base / name / "work")
    phases = [row["phase"] for row in rows]
    counts = [row["cancelling"] for row in rows]
    if matrix.expect == "fixed":
        check_explicit(run["tests"][1])
        need(
            phases == ["suppressed", "explicit", "next"]
            and counts == [1, 1, 1]
            and same_task(rows),
            rows,
        )
    elif workers:
        error = run["tests"][1]["exception"]
        need(
            error["type"] == "RunInfrastructureError"
            and "worker exited unexpectedly with code 1" in error["message"],
            error,
        )
        need(
            phases == ["suppressed", "explicit", "next"]
            and counts == [1, 1, 0]
            and same_task(rows[:2])
            and rows[2]["pid"] != rows[1]["pid"],
            rows,
        )
    else:
        need(
            phases == ["suppressed", "explicit"]
            and counts == [1, 1]
            and same_task(rows),
            rows,
        )
    matrix.record(name, {**matrix.summary[name], "trace": rows})


def reproduce_cancellation(matrix: Matrix) -> None:
    poisoned, victim, next_case = matrix.select(
        "cancellation", "suppressed_cancellation", "explicit_cancellation", "next_case"
    )
    (cleared,) = matrix.select("cancellation", "cleared_cancellation")
    matrix.scenario("cancellation-producer-alone", [poisoned], [PASS])
    for workers in [0, 1]:
        mode = "worker" if workers else "local"
        for control, selectors, states, phases in [
            ("fresh", [victim, next_case], [FAIL, PASS], ["explicit", "next"]),
            (
                "cleared",
                [cleared, victim, next_case],
                [PASS, FAIL, PASS],
                ["cleared", "explicit", "next"],
            ),
        ]:
            name = f"cancellation-{control}-{mode}"
            run = matrix.scenario(name, selectors, states, workers=workers)
            check_explicit(run["tests"][-2])
            rows = trace_rows(matrix.base / name / "work")
            need(
                [r["phase"] for r in rows] == phases
                and all(r["cancelling"] == 0 for r in rows)
                and same_task(rows),
                rows,
            )
    for workers, mode in [(0, "local"), (1, "worker")]:
        poisoned_cancellation(
            matrix,
            f"cancellation-poison-{mode}",
            [poisoned, victim, next_case],
            workers,
        )


def run_all(matrix: Matrix) -> None:  # noqa: C901, PLR0912 -- optional independent slices
    pairs = [
        (
            "env",
            "state",
            "env_producer",
            "env_victim",
            [PASS, FAIL],
            "env_fixed_failed_setup",
            ERROR,
        ),
        (
            "cwd",
            "state",
            "cwd_producer",
            "cwd_victim",
            [PASS, FAIL],
            "cwd_fixed_failed_body",
            FAIL,
        ),
        (
            "cache",
            "state",
            "cache_producer",
            "cache_victim",
            [PASS, FAIL],
            "cache_fixed_failed_body",
            FAIL,
        ),
        (
            "logging",
            "state",
            "logging_producer",
            "logging_victim",
            [PASS, FAIL],
            "logging_fixed_failed_body",
            FAIL,
        ),
        (
            "signal",
            "state",
            "signal_producer",
            "signal_victim",
            [PASS, FAIL],
            "signal_fixed_failed_body",
            FAIL,
        ),
        (
            "fd",
            "resources",
            "fd_producer",
            "fd_victim",
            [PASS, FAIL],
            "fd_fixed_failed_body",
            FAIL,
        ),
        (
            "db",
            "resources",
            "db_producer",
            "db_victim",
            [PASS, FAIL],
            "db_fixed_failed_setup",
            ERROR,
        ),
        (
            "child",
            "resources",
            "child_producer",
            "child_victim",
            [PASS, FAIL],
            "child_fixed_failed_body",
            FAIL,
        ),
        (
            "task",
            "managed",
            "task_abandoned",
            "task_victim",
            [FAIL, PASS],
            "task_fixed_failed_body",
            FAIL,
        ),
        (
            "thread",
            "managed",
            "thread_producer",
            "thread_victim",
            [FAIL, FAIL],
            "thread_fixed_failed_body",
            FAIL,
        ),
        (
            "context",
            "managed",
            "context_unreset_producer",
            "context_victim",
            [PASS, FAIL],
            "context_fixed_failed_body",
            FAIL,
        ),
    ]
    for pair in pairs:
        if matrix.enabled(pair[0]):
            matrix.pair(*pair)
    if matrix.enabled("false-green"):
        producer, victim, weak = matrix.select(
            "state", "cache_producer", "cache_victim", "cache_masks_defective_lookup"
        )
        matrix.scenario("false-green-alone-defect", [weak], [FAIL])
        for workers in [0, 1]:
            mode = "worker" if workers else "local"
            warm = matrix.scenario(
                f"false-green-{mode}",
                [producer, weak, weak],
                [PASS, PASS, PASS],
                workers=workers,
            )
            pids = {observations(t)[0]["pid"] for t in warm["tests"]}
            need(len(pids) == 1, pids)
            work = matrix.base / f"false-green-{mode}/work"
            matrix.scenario(
                f"false-green-fresh-{mode}",
                [weak, victim],
                [FAIL, PASS],
                workspace=work,
                workers=workers,
            )
        matrix.scenario(
            "false-green-reverse", [producer, weak], [FAIL, PASS], reverse=True
        )
        matrix.scenario(
            "false-green-fixed",
            [*matrix.select("state", "cache_fixed_failed_body"), weak],
            [FAIL, FAIL],
        )
    if matrix.enabled("order"):
        ordered = matrix.select("state", "env_producer", "env_victim")
        matrix.scenario("env-reversed-clean", ordered, [PASS, PASS], reverse=True)
        matrix.scenario("env-repeated", ordered[1:] + ordered, [PASS, PASS, FAIL])
        replay(matrix)
    if matrix.enabled("workers"):
        targets = matrix.select("state", "worker_split_producer", "worker_split_victim")
        run = matrix.scenario("workers-two-split", targets, [PASS, PASS], workers=2)
        producer, observer = [observations(t)[0] for t in run["tests"]]
        need(
            observer["producer_pid"] == producer["pid"] != observer["pid"],
            (producer, observer),
        )
        work = matrix.base / "workers-two-split/work"
        matrix.scenario(
            "workers-two-after-release",
            matrix.select("resources", "db_victim"),
            [PASS],
            workspace=work,
        )
    if matrix.enabled("temp"):
        temp_victims = matrix.select("managed", "temp_victim", "temp_session_victim")
        matrix.scenario("temp-alone", temp_victims, [PASS, PASS])
        temp = matrix.select(
            "managed",
            "temp_failed_body",
            "temp_failed_setup",
            "temp_victim",
            "temp_session_producer",
            "temp_session_victim",
        )
        for workers in [0, 1]:
            name = "temp-worker" if workers else "temp-local"
            run = matrix.scenario(
                name, temp, [FAIL, ERROR, PASS, PASS, PASS], workers=workers
            )
            work = matrix.base / name / "work"
            audit = []
            for label, survives in [
                ("retained", True),
                ("raw", True),
                ("session", False),
                ("default", False),
                ("setup", False),
            ]:
                target = Path((work / f"{label}.path").read_text())
                need(
                    target.parent == work
                    and not target.is_symlink()
                    and target.resolve().parent == work
                    and target.exists() == survives,
                    (target, survives),
                )
                audit.append(
                    {"label": label, "path": str(target), "after_cli": target.exists()}
                )
                if survives:
                    shutil.rmtree(target)
                    need(not target.exists(), target)
            (work.parent / "after-run.json").write_text(
                json.dumps(audit, indent=2) + "\n"
            )
            kept = run["retained_directories"]
            need(
                len(kept) == 1
                and kept[0]["reason"] == "failure"
                and kept[0]["scope"] == "function"
                and kept[0]["path"] == (work / "retained.path").read_text(),
                kept,
            )
    if matrix.enabled("positive"):
        targets = matrix.select(
            "managed", "task_control", "task_victim", "thread_control", "thread_victim"
        )
        for workers in [0, 1]:
            matrix.scenario(
                f"positive-{'worker' if workers else 'local'}",
                targets,
                [PASS] * 4,
                workers=workers,
            )
    if matrix.enabled("cancellation"):
        reproduce_cancellation(matrix)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--scratch",
        type=Path,
        required=True,
        help="existing disposable directory outside the checkout",
    )
    parser.add_argument(
        "--expect",
        choices=["original", "fixed"],
        required=True,
        help="required cancellation behavior; the wheel version cannot select it",
    )
    parser.add_argument(
        "--only",
        action="append",
        default=[],
        choices=[
            "env",
            "cwd",
            "cache",
            "logging",
            "signal",
            "fd",
            "db",
            "child",
            "task",
            "thread",
            "context",
            "false-green",
            "order",
            "workers",
            "temp",
            "positive",
            "cancellation",
        ],
    )
    args = parser.parse_args()
    need(
        bool(sys.flags.isolated) and sys.dont_write_bytecode, "invoke Python with -I -B"
    )
    need(
        sys.platform == "linux"
        and sys.implementation.name == "cpython"
        and sys.version_info[:2] == (3, 15)
        and not sysconfig.get_config_var("Py_GIL_DISABLED"),
        "this replay requires GIL-enabled CPython 3.15 on Linux",
    )
    need(
        bool(os.environ.get("UV_CACHE_DIR")),
        'export UV_CACHE_DIR="$(uv cache dir)" first',
    )
    scratch = args.scratch.resolve(strict=True)
    need(scratch.is_dir(), "--scratch must be a directory")
    for path in (scratch, Path.cwd().resolve()):
        need(
            not any((parent / ".git").exists() for parent in (path, *path.parents)),
            "run from and write evidence to a disposable directory outside the checkout",
        )
    # This process is the dedicated supervisor. Do not inherit automatic
    # child reaping (unreaped children prove group ownership during cleanup).
    signal.signal(signal.SIGCHLD, signal.SIG_DFL)
    subreaper()
    distribution = importlib.metadata.distribution("snektest")
    base = Path(tempfile.mkdtemp(prefix="matrix-", dir=scratch))
    print(base, flush=True)
    (base / "runtime.txt").write_text(
        f"{sys.executable}\n{sys.version}\n"
        f"Snektest {distribution.version}\n{distribution.locate_file('snektest')}\n"
        f"Expected cancellation: {args.expect}\n"
    )
    matrix = Matrix(base, set(args.only), args.expect)
    run_all(matrix)
    print(
        f"Verified {len(matrix.summary)} scenarios (cancellation expectation: {args.expect})"
    )


if __name__ == "__main__":
    main()

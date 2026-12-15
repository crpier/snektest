"""Replay the v0.17.0 green-run audit; keep command evidence outside the checkout."""

# ruff: noqa: INP001 -- standalone replay, not an importable package

lazy import argparse
lazy import json
lazy import os
lazy import signal
lazy import subprocess
lazy import sys
lazy import sysconfig
lazy from contextlib import suppress
lazy from pathlib import Path
lazy from typing import Any

lazy import snektest


def require(condition: object, message: object) -> None:
    if not condition:
        raise AssertionError(message)


def selector(case: str) -> str:
    return case if "::" in case else f"test_audit.py::test_{case}"


BAD_CALLBACK = "callback[check-broken-delivery]"
FORGOTTEN = "test_forgotten.py::test_forgotten"
AWAITED = "test_forgotten.py::test_awaited"
GREEN = {
    "task[cancel-after-failure]": "delivery raising\n",
    "task[drop-shield]": "Future exception was never retrieved",
    "task[drop-gather]": "Future exception was never retrieved",
    "task[ignore-gather-result]": "ignored result: DeliveryError: index failed",
    "callback[readiness-only]": "Exception in callback",
    "rejection[broad-broken]": "caught DeliveryError: index failed",
    "body_deadline[swallow]": "drain started\ndrain interrupted\n",
    "teardown_deadline[swallow]": "drain started\ndrain interrupted\n",
    FORGOTTEN: "",
}
HEALTHY = (
    "task[healthy]",
    "task[retrieve]",
    "callback[check-healthy-delivery]",
    "rejection[exact-healthy]",
    "body_deadline[healthy]",
    "teardown_deadline[healthy]",
    AWAITED,
)
RED = {
    "task[raw]": ("error", "DeliveryError"),
    "task[await-shield]": ("error", "DeliveryError"),
    "task[await-gather]": ("error", "DeliveryError"),
    BAD_CALLBACK: ("failed", "AssertionFailure"),
    "rejection[exact-broken]": ("failed", "AssertionFailure"),
    "body_deadline[propagate]": ("error", "TestTimeoutError"),
    "body_deadline[verify]": ("failed", "AssertionFailure"),
    "teardown_deadline[propagate]": ("passed", None),
}


class Replay:
    def __init__(self, evidence: Path) -> None:
        self.evidence = evidence
        self.cli = (sys.executable, "-I", "-m", "snektest", "--no-cache")
        self.env = {**os.environ, "XDG_CACHE_HOME": str(evidence / "cache")}

    def command(self, name: str, *argv: str, expected: int) -> str:
        with subprocess.Popen(  # noqa: S603 -- direct argv, user-supplied local executables
            argv,
            cwd=self.evidence,
            env=self.env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        ) as process:
            try:
                stdout, stderr = process.communicate(timeout=30)
            except BaseException:
                with suppress(ProcessLookupError):
                    os.killpg(process.pid, signal.SIGKILL)
                process.communicate()
                raise
        _ = (self.evidence / name).write_text(stdout, encoding="utf-8")
        _ = (self.evidence / f"{name}.stderr").write_text(stderr, encoding="utf-8")
        require(process.returncode == expected, (name, process.returncode, expected))
        print(f"{name}: exit {process.returncode}", flush=True)
        return stdout

    def report(
        self, name: str, *args: str, expected: int, kind: str = "test_run"
    ) -> dict[str, Any]:
        output = self.command(
            f"{name}.json",
            *self.cli,
            "--timeout",
            "1",
            "--json-output",
            *args,
            expected=expected,
        )
        result = json.loads(output)
        require(
            result["schema_version"] == 1 and result["framework_version"] == "0.17.0",
            name,
        )
        require((result["kind"], result["exit_code"]) == (kind, expected), name)
        return result


def rows(document: dict[str, Any], **expected: str) -> dict[str, Any]:
    require(document["selected_tests"] == len(expected), expected)
    observed = [(row["name"], row["status"]) for row in document["tests"]]
    require(
        observed == [(selector(case), status) for case, status in expected.items()],
        observed,
    )
    return dict(zip(expected, document["tests"], strict=True))


def async_audit(replay: Replay, mode: str, *flags: str) -> None:
    green = replay.report(f"{mode}-green", *flags, *map(selector, GREEN), expected=0)
    for case, row in rows(green, **dict.fromkeys(GREEN, "passed")).items():
        require(not row.get("background_failures"), row)
        output = (
            row["fixture_teardown_output"]
            if case.startswith("teardown")
            else row["captured_output"]
        )
        require(GREEN[case] in output, row)
        if case.startswith(("task[", "callback[", "rejection[")):
            require("delivery raising\n" in output, row)
        if "deadline" in case:
            require(output == GREEN[case], row)
        if case == FORGOTTEN:
            require(
                not output and any("was never awaited" in w for w in row["warnings"]),
                row,
            )
    require(green["fixture_teardown_failed"] == 0, mode)

    good = replay.report(
        f"{mode}-controls", *flags, *map(selector, HEALTHY), expected=0
    )
    controls = rows(good, **dict.fromkeys(HEALTHY, "passed"))
    require(
        not good["warnings"]
        and controls[AWAITED]["captured_output"] == "revision read\n",
        mode,
    )
    require(
        "drain completed\n"
        in controls["teardown_deadline[healthy]"]["fixture_teardown_output"],
        mode,
    )

    red = replay.report(f"{mode}-red", *flags, *map(selector, RED), expected=1)
    results = rows(red, **{case: status for case, (status, _) in RED.items()})
    for case, (_, error) in RED.items():
        require(results[case].get("exception", {}).get("type") == error, results[case])
    (raw,) = results["task[raw]"]["background_failures"]
    require(
        raw["exception"]["message"] == "index failed"
        and raw["origin"] == "task_cleanup",
        raw,
    )
    require(
        results[BAD_CALLBACK]["exception"]["message"] == "delivery did not commit", mode
    )
    mismatch = results["rejection[exact-broken]"]["exception"]
    require(mismatch["context"]["type"] == "DeliveryError", mismatch)
    (teardown,) = results["teardown_deadline[propagate]"]["fixture_teardown_failures"]
    require(teardown["exception"]["type"] == "FixtureTeardownTimeoutError", teardown)
    require(red["fixture_teardown_failed"] == 1, mode)


def selection_audit(replay: Replay, mode: str, *flags: str) -> None:
    outcomes = {"skipped": "skipped", "expected_failure[known]": "expected_failure"}
    status = replay.report(
        f"{mode}-nonpasses", *flags, *map(selector, outcomes), expected=0
    )
    _ = rows(status, **outcomes)
    fixed = "expected_failure[fixed]"
    _ = rows(
        replay.report(f"{mode}-xpass", *flags, selector(fixed), expected=1),
        **{fixed: "unexpected_pass"},
    )
    _ = rows(
        replay.report(
            f"{mode}-empty",
            *flags,
            "--allow-empty",
            "-k",
            "no_matching_probe",
            selector("task[healthy]"),
            expected=0,
        )
    )
    missing = replay.report(
        f"{mode}-missing-case",
        *flags,
        "--allow-empty",
        selector("task[missing]"),
        expected=2,
        kind="error",
    )
    require(missing["error"]["category"] == "collection", missing)

    progress = replay.evidence / f"{mode}-exit.jsonl"
    for marker in ("cleanup-ran", "exit-ran", "later-ran"):
        (replay.evidence / marker).unlink(missing_ok=True)
    interrupted = replay.report(
        f"{mode}-exit",
        *flags,
        "--progress-output",
        str(progress),
        *map(selector, (BAD_CALLBACK, "zero_exit", "later")),
        expected=1 if flags else 0,
        kind="test_run" if flags else "error",
    )
    events = map(json.loads, progress.read_text(encoding="utf-8").splitlines())
    require(
        any(
            e["event"] == "test_finished"
            and e["selector"] == selector(BAD_CALLBACK)
            and e["status"] == "failed"
            for e in events
        ),
        mode,
    )
    require((replay.evidence / "cleanup-ran").is_file(), mode)
    require((replay.evidence / "exit-ran").is_file(), mode)
    require((replay.evidence / "later-ran").is_file() == bool(flags), mode)
    if flags:
        worker = rows(
            interrupted,
            **{BAD_CALLBACK: "failed", "zero_exit": "error", "later": "passed"},
        )
        require(
            "worker exited unexpectedly with code 0"
            in worker["zero_exit"]["exception"]["message"],
            mode,
        )
    else:
        require("tests" not in interrupted, interrupted)
        require(interrupted["error"]["category"] == "interrupted", interrupted)
        require(interrupted["error"]["type"] == "SystemExit", interrupted)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--ty", type=Path, required=True, help="path to locked ty 1.4.0"
    )
    parser.add_argument(
        "evidence", type=Path, help="new directory outside the checkout"
    )
    args = parser.parse_args()
    require(os.name == "posix", "Replay uses POSIX process groups; validated on Linux.")
    require(
        sys.implementation.name == "cpython" and sys.version_info[:2] == (3, 15),
        "Requires CPython 3.15.",
    )
    require(
        not sysconfig.get_config_var("Py_GIL_DISABLED"), "Requires a GIL-enabled build."
    )
    require(snektest.__version__ == "0.17.0", "Run with the installed v0.17.0 wheel.")
    evidence = args.evidence.resolve()
    source = Path(__file__).resolve().parent
    require(
        not evidence.is_relative_to(source.parent.parent),
        "Use a directory outside the checkout.",
    )
    evidence.mkdir()
    for template in source.glob("test_*.py.txt"):
        _ = (evidence / template.stem).write_bytes(template.read_bytes())
    _ = (evidence / "pyproject.toml").write_text(
        '[tool.ty.rules]\nall = "error"\n\n[tool.ty.analysis]\n'
        "strict-equality-semantics = true\nstrict-generic-narrowing = true\n",
        encoding="utf-8",
    )
    _ = (evidence / "environment.txt").write_text(
        f"{sys.version}\n{snektest.__file__}\n", encoding="utf-8"
    )
    replay = Replay(evidence)
    ty = str(args.ty.absolute())
    require(
        replay.command("ty-version.txt", ty, "--version", expected=0).startswith(
            "ty 1.4.0"
        ),
        "wrong ty",
    )
    check = (
        ty,
        "check",
        "--python",
        sys.executable,
        "--python-version",
        "3.15",
        "--output-format",
        "concise",
    )
    _ = replay.command("ty-typed.txt", *check, "test_audit.py", expected=0)
    diagnostic = replay.command(
        "ty-forgotten.txt", *check, "test_forgotten.py", expected=1
    )
    errors = [line for line in diagnostic.splitlines() if "error[" in line]
    require(len(errors) == 1 and "error[unused-coroutine]" in errors[0], diagnostic)
    recorded = (
        *GREEN,
        *HEALTHY,
        *RED,
        "skipped",
        "expected_failure[known]",
        "expected_failure[fixed]",
        "zero_exit",
        "later",
    )
    collection = replay.command(
        "collection.txt",
        *replay.cli,
        "--collect-only",
        *map(selector, recorded),
        expected=0,
    )
    require(collection.splitlines()[:-1] == list(map(selector, recorded)), collection)
    for mode, flags in (("local", ()), ("worker", ("--workers", "1"))):
        async_audit(replay, mode, *flags)
        selection_audit(replay, mode, *flags)
    print("Audit matched v0.17.0 expectations.")


if __name__ == "__main__":
    main()

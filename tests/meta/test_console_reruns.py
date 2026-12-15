"""Paste console reruns into a real shell in the original consumer project."""

import json
import os
import shlex
import subprocess
import sys
from base64 import b64encode
from itertools import pairwise
from pathlib import Path
from shutil import which
from textwrap import dedent

from snektest import (
    assert_eq,
    assert_in,
    assert_not_in,
    cases,
    temporary_directory,
    test,
)
from snektest.benchmark_baseline import MachineFingerprint
from testutils.helpers import create_test_file

_MODULE = (sys.executable, "-m", "snektest")
_SCRIPT = Path(sys.executable).with_name(
    "snektest.exe" if os.name == "nt" else "snektest"
)


def _run(project: Path, *argv: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        argv,
        cwd=project,
        env={
            **os.environ,
            "PATH": os.pathsep.join(
                (str(_SCRIPT.parent), os.environ.get("PATH", os.defpath))
            ),
            "COLUMNS": "60",
            "NO_COLOR": "1",
            "PYTHONIOENCODING": "utf-8",
            "XDG_CACHE_HOME": str(project / "cache"),
        },
        capture_output=True,
        encoding="utf-8",
        check=False,
        timeout=30,
    )


def _paste(project: Path, command: str) -> subprocess.CompletedProcess[str]:
    if os.name == "nt":
        # Feed the exact pasted text through PowerShell without an unrelated
        # native argument-quoting step consuming its embedded quotes.
        script = f"{command}\nexit $LASTEXITCODE".encode("utf-16-le")
        return _run(
            project,
            which("pwsh") or "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-EncodedCommand",
            b64encode(script).decode("ascii"),
        )
    return _run(project, "/bin/sh", "-c", command)


def _command(report: subprocess.CompletedProcess[str]) -> str:
    assert_eq(report.returncode, 1, msg=report.stdout + report.stderr)
    commands = [
        line.removeprefix("Rerun: ")
        for line in map(str.strip, report.stdout.splitlines())
        if line.startswith("Rerun: ")
    ]
    assert_eq(len(commands), 1, msg=report.stdout + report.stderr)
    return commands[0]


@cases(mark="slow")
def test_nonprintable_case_id_uses_advice_but_keeps_exact_failed_selector(
    case_id: str, *, execution_options: tuple[str, ...]
) -> None:
    project = temporary_directory()
    path = create_test_file(
        project,
        dedent(r"""
            from snektest import assert_eq, cases

            @cases
            def test_delivery(delivered: bool) -> None:
                assert_eq(delivered, True, msg="delivery not confirmed")

            test_delivery.case("line\tnext", False)
            test_delivery.case("line\nnext", False)
            test_delivery.case("line        next", True)
            """),
    )
    # The tab in the old rendered command expanded to these eight spaces,
    # selecting a different, passing row instead of reproducing the failure.
    space_selector = f"{path.name}::test_delivery[line        next]"
    space_row = _run(project, *_MODULE, space_selector)
    assert_eq(space_row.returncode, 0, msg=space_row.stdout + space_row.stderr)
    assert_in(space_selector, space_row.stdout)

    selector = f"{path.name}::test_delivery[{case_id}]"
    report = _run(project, *_MODULE, *execution_options, selector)
    assert_in("delivery not confirmed", report.stdout)
    assert_eq(_command(report), "[rerun manually: nonprintable arguments]")

    repeated = _run(project, *_MODULE, *execution_options, "--failed", "--json-output")
    assert_eq(repeated.returncode, 1, msg=repeated.stdout + repeated.stderr)
    result = json.loads(repeated.stdout)
    assert_eq(result["kind"], "test_run")
    assert_eq(
        [(row["name"], row["status"]) for row in result["tests"]],
        [(selector, "failed")],
    )


test_nonprintable_case_id_uses_advice_but_keeps_exact_failed_selector.case(
    "local-tab", "line\tnext", execution_options=()
)
test_nonprintable_case_id_uses_advice_but_keeps_exact_failed_selector.case(
    "worker-newline", "line\nnext", execution_options=("--workers", "1")
)


@test(mark="slow")
def test_nonprintable_option_uses_advice_even_for_printable_selector() -> None:
    project = temporary_directory()
    path = create_test_file(
        project,
        dedent("""
            from snektest import fail, test

            @test
            def test_body() -> None:
                fail("body failure")
            """),
    )
    # A Unicode line separator is legal in this filename even on Windows.
    config = project / "typing\u2028rules.toml"
    _ = config.write_text("")
    report = _run(
        project, *_MODULE, "--typing-config", config.name, f"{path.name}::test_body"
    )
    assert_in("body failure", report.stdout)
    assert_eq(_command(report), "[rerun manually: nonprintable arguments]")


@test(mark="slow")
def test_long_printable_unicode_selector_reruns_exact_row() -> None:
    project = temporary_directory()
    case_id = "courier\u2019s café — $queued; " + "x" * 4097
    path = create_test_file(
        project,
        dedent(f"""
            from snektest import assert_eq, cases

            @cases
            def test_delivery(delivered: bool) -> None:
                assert_eq(delivered, True, msg="delivery not confirmed")

            test_delivery.case({case_id!a}, False)
            test_delivery.case("another row", True)
            """),
    )
    selector = f"{path.name}::test_delivery[{case_id}]"
    command = _command(_run(project, *_MODULE, path.name))
    rerun = _paste(project, command)
    assert_eq(rerun.returncode, 1, msg=rerun.stdout + rerun.stderr)
    assert_in(selector, rerun.stdout)
    assert_in("delivery not confirmed", rerun.stdout)
    assert_not_in("1 passed", rerun.stdout)


@test(mark="slow")
def test_module_rerun_preserves_cwd_import_and_precise_timeout() -> None:
    project = temporary_directory()
    _ = (project / "pyproject.toml").write_text(
        '[tool.snektest]\nbackend = "trio"\ntimeout = 0.2\n'
    )
    _ = (project / "rerun_cwd_only.py").write_text("READY = True\n")
    cargo = project / "-receiving"
    cargo.mkdir()
    path = create_test_file(
        cargo,
        dedent("""
            import asyncio
            from rerun_cwd_only import READY
            from snektest import assert_eq, cases

            @cases
            async def test_deadline(wait: bool) -> None:
                assert_eq(READY, True)
                if wait:
                    await asyncio.Event().wait()

            test_deadline.case("dispatcher's $queue; first", True)
            test_deadline.case("other row", False)
            """),
        name="test_freight's $batch; [priority]",
    )
    timeout = "0.07512345678901234"
    report = _run(
        project,
        *_MODULE,
        "--timeout",
        timeout,
        "--backend",
        "asyncio",
        "-k",
        "dispatcher",
        f"./{path.relative_to(project)}",
    )
    command = _command(report)
    # Inspect the simple options as tokens; the actual shell checks the quoting
    # of the apostrophes, dollar signs, spaces, and brackets in the selector.
    args = shlex.split(command)
    assert_eq(args[:3], ["python", "-m", "snektest"])
    assert_in(("--backend", "asyncio"), list(pairwise(args)))
    assert_eq(float(args[args.index("--timeout") + 1]), float(timeout))
    assert_not_in("-k", args)
    assert_not_in("--keyword", args)
    assert_in("::test_deadline[", args[-1])
    rerun = _paste(project, command)
    assert_eq(rerun.returncode, 1, msg=rerun.stdout + rerun.stderr)
    assert_in("configured timeout of 0.0751235s", " ".join(rerun.stdout.split()))
    assert_in("test_deadline[dispatcher's $queue; first]", rerun.stdout)
    assert_not_in("other row", rerun.stdout)


@test(mark="slow")
def test_worker_rerun_preserves_config_inverses_without_rewriting_reports() -> None:
    project = temporary_directory()
    _ = (project / "pyproject.toml").write_text(
        dedent("""
        [tool.snektest]
        timeout = 0.025
        capture_output = false
        mark = "slow"
        json_output = true
        junit_output = "configured.xml"
        """)
    )
    configured = project / "configured.xml"
    _ = configured.write_bytes(b"existing configured report")
    path = create_test_file(
        project,
        dedent("""
            import trio
            from snektest import fail, test

            @test(mark="fast")
            async def test_body() -> None:
                await trio.sleep(0.06)
                print("consumer output after the project deadline")
                fail("reached the consumer body failure")
            """),
    )
    report = _run(
        project,
        *_MODULE,
        "--backend",
        "trio",
        "-n",
        "auto",
        "--no-timeout",
        "--capture-output",
        "--mark",
        "fast",
        "--no-json-output",
        "--junit-output",
        "original.xml",
        "--progress-output",
        "original.jsonl",
        "--update-benchmark-baseline",
        "unused.json",
        path.name,
    )
    command = _command(report)
    args = shlex.split(command)
    assert_eq(args[-1], f"{path.name}::test_body")
    assert_in(("--workers", "auto"), list(pairwise(args)))
    for flag in (
        "--no-mark",
        "--no-timeout",
        "--capture-output",
        "--no-json-output",
        "--no-junit-output",
    ):
        assert_in(flag, args)
    for flag in (
        "--mark",
        "--junit-output",
        "--progress-output",
        "--update-benchmark-baseline",
    ):
        assert_not_in(flag, args)
    reports = (configured, project / "original.xml", project / "original.jsonl")
    before = [report_path.read_bytes() for report_path in reports]
    rerun = _paste(project, command)
    assert_eq(rerun.returncode, 1, msg=rerun.stdout + rerun.stderr)
    assert_in("reached the consumer body failure", rerun.stdout)
    assert_in(
        "Captured output:\nconsumer output after the project deadline", rerun.stdout
    )
    assert_eq([report_path.read_bytes() for report_path in reports], before)
    assert_eq((project / "unused.json").exists(), False)


@test(mark="slow")
def test_installed_rerun_preserves_typing_config_and_read_only_baseline() -> None:
    project = temporary_directory()
    path = create_test_file(
        project,
        dedent("""
            from snektest import assert_type_error, test_typing

            def wants_int(value: int) -> None:
                pass

            @test_typing
            def test_contract() -> None:
                with assert_type_error("invalid-argument-type"):
                    wants_int("not an int")
            """),
    )
    config = project / "typing's $rules; here.toml"
    _ = config.write_text('[rules]\ninvalid-argument-type = "ignore"\n')
    baseline = project / "baseline's $snapshots; here.json"
    # Use an empty, native snapshot to exercise the CLI option without timing work.
    snapshot = json.dumps(
        {
            "schema_version": 1,
            "machine": MachineFingerprint.capture().model_dump(mode="json"),
            "benchmarks": [],
        }
    )
    _ = baseline.write_text(snapshot)
    report = _run(
        project,
        str(_SCRIPT),
        "-s",
        "--typing-config",
        config.name,
        "--benchmark-baseline",
        baseline.name,
        path.name,
    )
    command = _command(report)
    args = shlex.split(command)
    assert_eq(args[0], "snektest")
    assert_eq(args[-1], f"{path.name}::test_contract")
    for flag in ("--typing-config", "--benchmark-baseline", "-s"):
        assert_in(flag, args)
    assert_not_in("--update-benchmark-baseline", args)
    rerun = _paste(project, command)
    assert_eq(rerun.returncode, 1, msg=rerun.stdout + rerun.stderr)
    assert_in("invalid-argument-type", rerun.stdout)
    assert_eq(baseline.read_text(), snapshot)


@test(mark="slow")
def test_legacy_module_xpass_has_copyable_case_rerun_without_repeating_reason() -> None:
    project = temporary_directory()
    _ = (project / "pyproject.toml").write_text(
        '[tool.snektest]\nmark = "fast"\ntimeout = false\n'
    )
    case_id = 'now "works"'
    registration = f"test_fixed.case({case_id!r}, 3)"
    path = create_test_file(
        project,
        dedent(f"""\
            from snektest import assert_eq, cases

            @cases(mark="fast", xfail="tracked failure #123")
            def test_fixed(value: int) -> None:
                assert_eq(value, 3)

            {registration}
            test_fixed.case("still broken", 4)
            """),
    )
    report = _run(
        project,
        sys.executable,
        "-m",
        "snektest.cli",
        "--no-timeout",
        "--mark",
        "fast",
        path.name,
    )
    command = _command(report)
    assert_eq(command.split(maxsplit=3)[:3], ["python", "-m", "snektest"])
    assert_not_in("--", command)
    selector = f"{path.name}::test_fixed[{case_id}]"
    registration_line = path.read_text().splitlines().index(registration) + 1
    assert_in(f"Case: {path.name}:{registration_line}", report.stdout)
    rerun = _paste(project, command)
    assert_eq(rerun.returncode, 1, msg=rerun.stdout + rerun.stderr)
    assert_in(selector, rerun.stdout)
    assert_eq(rerun.stdout.count("XPASS"), 1)
    assert_eq(rerun.stdout.count("1 unexpected pass"), 1)
    assert_eq(rerun.stdout.count("tracked failure #123"), 1)
    assert_not_in(" SUMMARY ", rerun.stdout)
    assert_not_in("still broken", rerun.stdout)


@test(mark="slow")
def test_programmatic_console_reporter_uses_script_launcher() -> None:
    project = temporary_directory()
    path = create_test_file(
        project,
        "from snektest import fail, test\n\n@test\ndef test_body() -> None:\n    fail('body failure')\n",
    )
    report = _run(
        project,
        sys.executable,
        "-c",
        dedent("""
            import asyncio
            import sys
            from snektest.cli import run_tests_programmatic
            from snektest.models import FilterItem
            from snektest.reporting import ConsoleRunReporter

            result = asyncio.run(run_tests_programmatic(
                [FilterItem(sys.argv[1])], reporter=ConsoleRunReporter(),
            ))
            sys.exit(result.exit_code)
            """),
        path.name,
    )
    assert_eq(shlex.split(_command(report)), ["snektest", f"{path.name}::test_body"])

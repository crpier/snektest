"""Exercise full order replay by pasting the console command into a shell."""

import os
import subprocess
import sys
from base64 import b64encode
from pathlib import Path
from shutil import which
from textwrap import dedent

from snektest import (
    assert_eq,
    assert_false,
    assert_in,
    assert_not_in,
    cases,
    temporary_directory,
    test,
)
from snektest._rerun import order_replay_command
from testutils.helpers import create_test_file

_REPLAY = "Replay order: "
_RERUN = "Rerun: "


def _run(project: Path, *argv: str, code: int) -> str:
    report = subprocess.run(
        argv,
        cwd=project,
        env={
            **os.environ,
            "PATH": os.pathsep.join(
                (str(Path(sys.executable).parent), os.environ.get("PATH", os.defpath))
            ),
            "COLUMNS": "40",
            "NO_COLOR": "1",
            "PYTHONIOENCODING": "utf-8",
            "XDG_CACHE_HOME": str(project / "cache"),
        },
        capture_output=True,
        encoding="utf-8",
        check=False,
        timeout=30,
    )
    assert_eq(report.returncode, code, msg=report.stdout + report.stderr)
    return report.stdout


def _cli(project: Path, *args: str, code: int) -> str:
    return _run(project, sys.executable, "-m", "snektest", *args, code=code)


def _paste(project: Path, command: str, *, code: int) -> str:
    if os.name == "nt":
        script = f"{command}\nexit $LASTEXITCODE".encode("utf-16-le")
        return _run(
            project,
            which("pwsh") or "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-EncodedCommand",
            b64encode(script).decode("ascii"),
            code=code,
        )
    return _run(project, "/bin/sh", "-c", command, code=code)


def _command(output: str, prefix: str) -> str:
    commands = [
        line.removeprefix(prefix)
        for line in output.splitlines()
        if line.startswith(prefix)
    ]
    assert_eq(len(commands), 1, msg=output)
    return commands[0]


@test(mark="slow")
def test_order_replay_keeps_full_selection_without_writing_reports_or_history() -> None:
    project = temporary_directory()
    _ = (project / "pyproject.toml").write_text(
        '[tool.snektest]\nmark = "slow"\njson_output = true\njunit_output = "configured.xml"\n',
        encoding="utf-8",
    )
    configured = project / "configured.xml"
    _ = configured.write_bytes(b"existing configured report")
    cargo = project / "-cargo"
    cargo.mkdir()
    suite = create_test_file(
        cargo,
        dedent("""
            from snektest import cases, fail, test

            prepared: list[int] = []

            @test(mark="fast")
            def test_order_prepare() -> None:
                prepared.append(1)

            @cases(mark="fast")
            def test_order_probe(expected: tuple[int, ...]) -> None:
                if tuple(prepared) == expected:
                    fail("order-sensitive probe failed")

            test_order_probe.case("agent's $queue; first", (1, 1))

            @test(mark="slow")
            def test_order_wrong_mark() -> None:
                fail("wrong marker body ran")

            @test(mark="fast")
            def test_order_excluded() -> None:
                fail("keyword-excluded body ran")

            @test(mark="fast")
            def test_order_later() -> None:
                fail("fail-fast did not stop")
            """),
        name="test_box's $label; [priority]",
    )
    path = f"./{cargo.name}/{suite.name}"
    probe = f"{path}::test_order_probe[agent's $queue; first]"
    prepare = f"{path}::test_order_prepare"
    output = _cli(
        project,
        "--reverse",
        "--allow-empty",
        "--fail-fast",
        "--mark",
        "fast",
        "-k",
        "order and not excluded",
        "--no-json-output",
        "--junit-output",
        "original.xml",
        "--progress-output",
        "original.jsonl",
        f"{path}::test_order_later",
        probe,
        prepare,
        prepare,
        f"{path}::test_order_excluded",
        f"{path}::test_order_wrong_mark",
        code=1,
    )
    assert_in("order-sensitive probe failed", output)
    replay = _command(output, _REPLAY)
    assert_in("--no-cache", replay)
    assert_in("--allow-empty", replay)
    assert_in("--fail-fast", replay)
    assert_eq(replay.count("test_order_prepare"), 2)
    singleton = _command(output, _RERUN)

    failed = _cli(project, "--failed", "--no-json-output", "--no-junit-output", code=0)
    assert_not_in(_REPLAY, failed)
    assert_not_in("order-sensitive probe failed", _paste(project, singleton, code=0))

    original_xml = project / "original.xml"
    original_progress = project / "original.jsonl"
    original_xml.unlink()
    original_progress.unlink()
    reproduced = _paste(project, replay, code=1)
    assert_in("order-sensitive probe failed", reproduced)
    assert_not_in("fail-fast did not stop", reproduced)
    assert_eq(_command(reproduced, _REPLAY), replay)
    assert_eq(configured.read_bytes(), b"existing configured report")
    assert_false(original_xml.exists())
    assert_false(original_progress.exists())
    history = _cli(
        project,
        "--failed",
        "--collect-only",
        "--no-json-output",
        "--no-junit-output",
        code=0,
    )
    assert_in("No failed tests in the last completed run.", history)


@test(mark="slow")
def test_order_replay_for_global_teardown_only_and_not_for_green() -> None:
    project = temporary_directory()
    _ = (project / "pyproject.toml").write_text(
        '[tool.snektest]\ntest_paths = ["examples"]\n', encoding="utf-8"
    )
    directory = project / "examples"
    directory.mkdir()
    _ = create_test_file(
        directory,
        dedent("""
            from collections.abc import Generator
            from snektest import fail, fixture, test

            @fixture(scope="session")
            def session() -> Generator[None]:
                yield
                fail("session cleanup failure")

            @fixture(scope="run")
            def whole_run() -> Generator[None]:
                yield
                fail("run cleanup failure")

            @test
            def test_green() -> None:
                pass

            @test
            def test_with_cleanup() -> None:
                session()
                whole_run()
            """),
    )
    green = _cli(project, "--shuffle", "0009", "-k", "green", code=0)
    assert_not_in(_REPLAY, green)
    output = _cli(project, "--shuffle", "0009", code=1)
    assert_not_in(_RERUN, output)
    command = _command(output, _REPLAY)
    assert_in("--shuffle", command)
    assert_in("--no-cache", command)
    replayed = _paste(project, command, code=1)
    assert_in("session cleanup failure", replayed)
    assert_in("run cleanup failure", replayed)
    assert_eq(_command(replayed, _REPLAY), command)


@test(mark="slow")
def test_unsafe_order_replay_shows_advice_once_for_repeated_failure() -> None:
    project = temporary_directory()
    suite = create_test_file(
        project,
        dedent("""
            from snektest import fail, test

            @test
            def test_broken() -> None:
                fail("broken")
            """),
    )
    output = _cli(
        project, "--reverse", "-k", "broken\tor missing", suite.name, suite.name, code=1
    )
    assert_eq(output.count(_RERUN), 2)
    assert_eq(
        _command(output, _REPLAY), "[rerun the original invocation with --no-cache]"
    )


@cases(mark="fast")
def test_unsafe_order_replay_uses_advice(value: str) -> None:
    assert_eq(
        order_replay_command(("snektest", "--reverse", "--no-cache"), (value,)),
        "[rerun the original invocation with --no-cache]",
    )


test_unsafe_order_replay_uses_advice.case("control", "test_example\x1b.py")
test_unsafe_order_replay_uses_advice.case("newline", "test_example\n.py")
test_unsafe_order_replay_uses_advice.case("overlong", "x" * 5000)


@test(mark="fast")
def test_order_replay_disambiguates_positionals() -> None:
    assert_eq(
        order_replay_command(
            ("snektest", "--reverse", "--no-cache"),
            ("examples", "example", "-suite.py", "examples"),
        ),
        "snektest --reverse --no-cache ./examples ./example ./-suite.py ./examples",
    )

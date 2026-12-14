"""Exercise CLI reporting policy through standalone commands and real reports."""

import json
import os
import subprocess
import sys
from pathlib import Path
from textwrap import dedent
from xml.etree import ElementTree

from snektest import (
    assert_eq,
    assert_in,
    assert_is_not_none,
    assert_not_in,
    cases,
    temporary_directory,
)


def _cli(
    directory: Path, *args: str, no_cache: bool = True
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["XDG_CACHE_HOME"] = str(directory / "cache")
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "snektest",
            *(["--no-cache"] if no_cache else []),
            *args,
        ],
        cwd=directory,
        env=env,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )


def _output_mode(directory: Path, *, json_output: bool) -> str:
    # Exercise both overrides of the opposite project default, including
    # re-enabling capture so JUnit receives the case output.
    _ = (directory / "pyproject.toml").write_text(
        f"[tool.snektest]\njson_output = {str(not json_output).lower()}\n"
        "capture_output = false\n",
        encoding="utf-8",
    )
    return "--json-output" if json_output else "--no-json-output"


def _junit_cases(report: Path) -> dict[str, ElementTree.Element]:
    suite = ElementTree.parse(report).getroot()  # noqa: S314 -- this test wrote the report
    return {element.attrib["name"]: element for element in suite.findall("testcase")}


@cases(mark="slow")
def test_junit_retains_output_across_reporting_modes(
    worker_args: tuple[str, ...], baseline_args: tuple[str, ...], *, json_output: bool
) -> None:
    directory = temporary_directory()
    output_flag = _output_mode(directory, json_output=json_output)
    source = directory / "test_printing.py"
    _ = source.write_text(
        dedent("""\
            from collections.abc import Generator
            from snektest import fixture, test

            @fixture
            def resource(label: str) -> Generator[None]:
                yield None
                print(f"teardown {label}")

            @test
            def test_passes() -> None:
                _ = resource("pass")
                print("body pass")

            @test
            def test_fails() -> None:
                _ = resource("fail")
                print("body fail")
                assert 1 == 2
            """),
        encoding="utf-8",
    )
    passed = f"{source}::test_passes"
    failed = f"{source}::test_fails"
    if baseline_args and baseline_args[0] == "--benchmark-baseline":
        seed = _cli(directory, "--update-benchmark-baseline", "baseline.json", passed)
        assert_eq(seed.returncode, 0, msg=seed.stdout + seed.stderr)

    report = directory / "report.xml"
    flags = (
        output_flag,
        "--capture-output",
        "--junit-output",
        str(report),
        *worker_args,
        *baseline_args,
    )
    completed = _cli(directory, *flags, passed)
    assert_eq(completed.returncode, 0, msg=completed.stdout + completed.stderr)
    results = _junit_cases(report)
    assert_eq(list(results), [passed])
    assert_eq(results[passed].findtext("system-out"), "body pass\nteardown pass\n")
    if json_output:
        entry = json.loads(completed.stdout)["tests"][0]
        assert_eq(entry["name"], passed)
        assert_eq(entry["captured_output"], "body pass\n")
        assert_eq(entry["fixture_teardown_output"], "teardown pass\n")
    else:
        assert_in("1 passed", completed.stdout)

    completed = _cli(directory, *flags, passed, failed)
    assert_eq(completed.returncode, 1, msg=completed.stdout + completed.stderr)
    results = _junit_cases(report)
    assert_eq(list(results), [passed, failed])
    assert_eq(results[passed].findtext("system-out"), "body pass\nteardown pass\n")
    assert_eq(results[failed].findtext("system-out"), "body fail\nteardown fail\n")
    failure = assert_is_not_none(results[failed].find("failure"))
    assert_eq(failure.attrib["type"], "AssertionFailure")


for _worker_id, _worker_args in (("local", ()), ("worker", ("--workers", "1"))):
    for _baseline_id, _baseline_args in (
        ("ordinary", ()),
        ("update", ("--update-benchmark-baseline", "baseline.json")),
        ("compare", ("--benchmark-baseline", "baseline.json")),
    ):
        for _output_id, _json_output in (("console", False), ("json", True)):
            test_junit_retains_output_across_reporting_modes.case(
                f"{_worker_id}-{_baseline_id}-{_output_id}",
                _worker_args,
                _baseline_args,
                json_output=_json_output,
            )


@cases(mark="slow")
def test_system_exit_interrupts_without_replacing_history(
    code: str, expected: int, *, json_output: bool, hosted: bool, message: str = ""
) -> None:
    directory = temporary_directory()
    output_flag = _output_mode(directory, json_output=json_output)
    source = directory / "test_exit.py"
    _ = source.write_text(
        dedent(f"""\
            from collections.abc import Generator
            from pathlib import Path
            from snektest import fixture, test

            @fixture(scope="run")
            def dependency() -> Generator[None]:
                yield None
                _ = Path("cleaned").write_text("dependency cleaned", encoding="utf-8")

            @fixture(scope="run")
            def interrupt_host() -> Generator[None]:
                _ = dependency()
                print("uncaptured before exit")
                raise SystemExit({code})
                yield None

            @test
            def test_interrupt() -> None:
                if {hosted!r}:
                    _ = interrupt_host()
                    return
                _ = dependency()
                print("uncaptured before exit")
                raise SystemExit({code})

            @test
            def test_later() -> None:
                _ = Path("later").touch()

            @test
            def test_previous_failure() -> None:
                assert 1 == 2
            """),
        encoding="utf-8",
    )
    previous = f"{source.name}::test_previous_failure"
    seed = _cli(directory, "--json-output", previous, no_cache=False)
    assert_eq(seed.returncode, 1, msg=seed.stdout + seed.stderr)

    progress = directory / "progress.jsonl"
    completed = _cli(
        directory,
        output_flag,
        "-s",
        "--progress-output",
        str(progress),
        *(("--workers", "1") if hosted else ()),
        f"{source}::test_interrupt",
        f"{source}::test_later",
        no_cache=False,
    )
    assert_eq(completed.returncode, expected, msg=completed.stdout + completed.stderr)
    records = [json.loads(line) for line in progress.read_text().splitlines()]
    terminal = records[-1]
    assert_eq(
        (terminal["event"], terminal["status"], terminal["exit_code"]),
        ("run_finished", "interrupted", expected),
    )
    assert_eq((directory / "cleaned").read_text(), "dependency cleaned")
    assert_eq((directory / "later").exists(), False)

    if message:
        assert_not_in(json.dumps(message), progress.read_text())
    if json_output:
        report = json.loads(completed.stdout)
        assert_eq(completed.stderr, "")
        assert_eq((report["kind"], report["exit_code"]), ("error", expected))
        assert_eq(report["error"]["category"], "interrupted")
        assert_eq(report["error"]["type"], "SystemExit")
        assert_in("uncaptured before exit\n", report["uncaptured_output"])
        if message:
            assert_eq(report["error"]["message"], message)
            assert_not_in(message, report["uncaptured_output"])
    else:
        assert_eq(completed.stderr, f"{message}\n" if message else "")
        if message and not hosted:
            assert_not_in(message, completed.stdout)
        assert_in("uncaptured before exit\n", completed.stdout)
        assert_not_in('"schema_version"', completed.stdout)

    history = _cli(
        directory, "--failed", "--collect-only", "--json-output", no_cache=False
    )
    assert_eq(history.returncode, 0, msg=history.stdout + history.stderr)
    assert_eq(
        [entry["name"] for entry in json.loads(history.stdout)["tests"]], [previous]
    )


for _origin_id, _hosted in (("local", False), ("host", True)):
    for _code_id, _code, _expected, _message in (
        ("zero", "0", 0, ""),
        ("integer", "7", 7, ""),
        ("none", "None", 2, ""),
        ("text", repr("private exit message"), 2, "private exit message"),
    ):
        for _output_id, _json_output in (("console", False), ("json", True)):
            test_system_exit_interrupts_without_replacing_history.case(
                f"{_origin_id}-{_code_id}-{_output_id}",
                _code,
                _expected,
                json_output=_json_output,
                hosted=_hosted,
                message=_message,
            )

for _output_id, _json_output in (("console", False), ("json", True)):
    test_system_exit_interrupts_without_replacing_history.case(
        f"local-float-{_output_id}",
        "2.5",
        2,
        json_output=_json_output,
        hosted=False,
        message="2.5",
    )


@cases(mark="slow")
def test_json_collection_error_uses_one_safe_diagnostic(phase: tuple[str, ...]) -> None:
    directory = temporary_directory()
    output_flag = _output_mode(directory, json_output=True)
    source = directory / "test_bad_import.py"
    _ = source.write_text(
        dedent("""\
            import os
            import sys
            from typing import override
            from warnings import warn
            from snektest import CollectionError

            class BadImport(CollectionError):
                @override
                def __str__(self) -> str:
                    print("formatting import error", file=sys.stderr)
                    raise RuntimeError("broken formatter")

            print("import output")
            warn("import warning", stacklevel=1)
            _ = os.write(1, b"import descriptor output\\n")
            raise BadImport("original error")
            """),
        encoding="utf-8",
    )
    completed = _cli(directory, output_flag, "--capture-output", *phase, source.name)

    report = json.loads(completed.stdout)
    assert_eq((completed.returncode, report["exit_code"]), (2, 2))
    assert_eq(completed.stderr, "")
    assert_eq((report["kind"], report["error"]["category"]), ("error", "collection"))
    assert_eq(report["error"]["type"], "BadImport")
    assert_eq(report["error"]["message"], "<str failed: RuntimeError>")
    assert_eq(report["collection_output"], "import output\n")
    (warning,) = report["collection_warnings"]
    assert_in("import warning", warning)
    assert_eq(
        report["uncaptured_output"],
        "import descriptor output\nformatting import error\n",
    )


test_json_collection_error_uses_one_safe_diagnostic.case("collect", ("--collect-only",))
test_json_collection_error_uses_one_safe_diagnostic.case("run", ())

"""Exercise last-failed history through the standalone CLI, not its storage."""

import json
import os
import subprocess
import sys
from pathlib import Path
from textwrap import dedent
from typing import Any

from snektest import (
    assert_eq,
    assert_false,
    assert_in,
    cases,
    skip,
    temporary_directory,
    test,
)

_SUITE = "test_consumer.py"
_CACHE_DIR = "cache"
_BASIC = """
    from snektest import fail, test

    @test
    def test_broken() -> None:
        fail("broken")

    @test
    def test_clean() -> None:
        pass

    @test
    def test_interrupt() -> None:
        raise KeyboardInterrupt
    """


def _project(source: str) -> Path:
    project = temporary_directory() / "project"
    project.mkdir()
    _ = (project / "pyproject.toml").write_text("[tool.snektest]\n", encoding="utf-8")
    _ = (project / _SUITE).write_text(dedent(source), encoding="utf-8")
    return project


def _cli(
    project: Path, *args: str, code: int, cwd: Path | None = None
) -> subprocess.CompletedProcess[str]:
    run = subprocess.run(
        [sys.executable, "-m", "snektest", *args],
        cwd=project if cwd is None else cwd,
        env={
            **os.environ,
            "XDG_CACHE_HOME": str(project.parent / _CACHE_DIR),
            "PYTHONIOENCODING": "utf-8",
        },
        capture_output=True,
        encoding="utf-8",
        check=False,
        timeout=30,
    )
    assert_eq(run.returncode, code, msg=f"{args!r}\n{run.stdout}{run.stderr}")
    return run


def _json_cli(
    project: Path, *args: str, code: int, kind: str, cwd: Path | None = None
) -> dict[str, Any]:
    run = _cli(project, "--json-output", *args, code=code, cwd=cwd)
    document = json.loads(run.stdout)
    assert_eq(document["schema_version"], 1)
    assert_eq(document["exit_code"], code)
    assert_eq(document["kind"], kind)
    return document


def _history(project: Path, *, cwd: Path | None = None) -> dict[str, Any]:
    return _json_cli(
        project, "--failed", "--collect-only", code=0, kind="collection", cwd=cwd
    )


def _names(document: dict[str, Any]) -> list[str]:
    return [entry["name"].partition("::")[2] for entry in document["tests"]]


@test(mark="slow")
def test_failed_preserves_actionable_occurrences_in_worker_order() -> None:
    project = _project("""
        from collections.abc import Generator

        from snektest import assert_eq, cases, fail, fixture, skip, test

        @cases
        def test_price(actual: int) -> None:
            assert_eq(actual, 7)

        test_price.case("bad row", 3)
        test_price.case("good row", 7)

        @fixture
        def clean_up() -> Generator[None]:
            yield
            fail("function cleanup")

        @fixture(scope="session")
        def session() -> Generator[int]:
            yield 1
            fail("session cleanup")

        @fixture(scope="run")
        def whole_run() -> Generator[int]:
            yield 2
            fail("run cleanup")

        @test
        def test_cleanup() -> None:
            clean_up()
            clean_up()

        @test
        def test_global_cleanup() -> None:
            assert_eq(session() + whole_run(), 3)

        @test
        def test_error() -> None:
            raise ValueError("bad value")

        @test
        def test_skip() -> None:
            skip("not applicable")

        @test(xfail="expected failure")
        def test_xfail() -> None:
            fail("still broken")

        @test(xfail="expected failure")
        def test_xpass() -> None:
            pass
        """)
    mixed = [
        "test_xpass",
        "test_price[good row]",
        "test_price[bad row]",
        "test_skip",
        "test_cleanup",
        "test_error",
        "test_xfail",
        "test_price[bad row]",
        "test_global_cleanup",
    ]
    initial = _json_cli(
        project, *(f"{_SUITE}::{name}" for name in mixed), code=1, kind="test_run"
    )
    assert_eq(_names(initial), mixed)
    assert_eq(initial["fixture_teardown_failed"], 2)
    assert_eq(initial["session_teardown_failed"], 1)
    assert_eq(initial["run_teardown_failed"], 1)

    actionable = [
        "test_xpass",
        "test_price[bad row]",
        "test_cleanup",
        "test_error",
        "test_price[bad row]",
    ]
    assert_eq(_names(_history(project)), actionable)
    rerun = _json_cli(project, "--failed", "--workers", "2", code=1, kind="test_run")
    assert_eq(_names(rerun), actionable)
    assert_eq(
        [row["status"] for row in rerun["tests"]],
        ["unexpected_pass", "failed", "passed", "error", "failed"],
    )

    stopped = _json_cli(project, "--failed", "-x", code=1, kind="test_run")
    assert_eq((stopped["selected_tests"], stopped["stopped_early"]), (5, True))
    assert_eq(_names(stopped), ["test_xpass"])
    assert_eq(_names(_history(project)), ["test_xpass"])


@cases(mark="slow")
def test_failed_rejects_stale_selector_before_bodies(
    name: str, original: str, replacement: str, *, workers: tuple[str, ...] = ()
) -> None:
    project = _project("""
        from pathlib import Path
        from snektest import cases, fail, test

        @test(mark="fast")
        def test_survives() -> None:
            Path(__file__).with_name("ran").touch()
            fail("would run before the stale selector")

        @test(mark="slow")
        def test_old() -> None:
            fail("old plain case")

        @cases(mark="slow")
        def test_rows(amount: int) -> None:
            fail(f"old row: {amount}")

        test_rows.case("old row", 7)
        """)
    suite = project / _SUITE
    selected = f"{_SUITE}::{name}"
    _ = _json_cli(
        project, f"{_SUITE}::test_survives", selected, code=1, kind="test_run"
    )
    body_marker = project / "ran"
    body_marker.unlink()
    source = suite.read_text(encoding="utf-8")
    _ = suite.write_text(source.replace(original, replacement), encoding="utf-8")

    error = _json_cli(
        project,
        "--failed",
        "--allow-empty",
        "--mark",
        "fast",
        "-k",
        "survives",
        *workers,
        code=2,
        kind="error",
    )
    assert_in(name.partition("[")[0], error["error"]["message"])
    assert_false(body_marker.exists())

    _ = suite.write_text(source, encoding="utf-8")
    assert_eq(_names(_history(project)), ["test_survives", name])
    assert_false(body_marker.exists())


test_failed_rejects_stale_selector_before_bodies.case(
    "renamed-function", "test_old", "def test_old()", "def test_replacement()"
)
test_failed_rejects_stale_selector_before_bodies.case(
    "deleted-row",
    "test_rows[old row]",
    'test_rows.case("old row", 7)',
    'test_rows.case("new row with a different spelling", 7)',
    workers=("--workers", "1"),
)
test_failed_rejects_stale_selector_before_bodies.case(
    "plain-became-parameterized",
    "test_old",
    '@test(mark="slow")\ndef test_old() -> None:\n    fail("old plain case")',
    '@cases(mark="slow")\ndef test_old(amount: int) -> None:\n'
    '    fail(f"new row: {amount}")\n\ntest_old.case("replacement", 7)',
)


@test(mark="slow")
def test_failed_uses_current_project_and_only_explicit_narrowing() -> None:
    project = _project("""
        from snektest import fail, test

        @test(mark="fast")
        def test_red_fast() -> None:
            fail("red fast")

        @test(mark="fast")
        def test_blue_fast() -> None:
            fail("blue fast")

        @test(mark="slow")
        def test_red_slow() -> None:
            fail("red slow")
        """)
    _ = _json_cli(project, _SUITE, code=1, kind="test_run")
    _ = (project / "pyproject.toml").write_text(
        '[tool.snektest]\ntest_paths = ["not-present"]\nmark = "medium"\n',
        encoding="utf-8",
    )
    subdirectory = project / "nested"
    subdirectory.mkdir()
    assert_eq(
        _names(_history(project, cwd=subdirectory)),
        ["test_red_fast", "test_blue_fast", "test_red_slow"],
    )

    narrowed = _json_cli(
        project,
        "--failed",
        "--mark",
        "fast",
        "-k",
        "red",
        code=1,
        kind="test_run",
        cwd=subdirectory,
    )
    assert_eq(_names(narrowed), ["test_red_fast"])
    assert_eq(_names(_history(project)), ["test_red_fast"])

    _ = (subdirectory / "pyproject.toml").write_text(
        "[tool.snektest]\n", encoding="utf-8"
    )
    _ = _json_cli(project, "--failed", code=2, kind="error", cwd=subdirectory)


@test(mark="slow")
def test_failed_distinguishes_empty_from_absent_and_obeys_no_cache() -> None:
    project = _project(_BASIC)
    clean = f"{_SUITE}::test_clean"
    broken = f"{_SUITE}::test_broken"
    _ = _json_cli(project, broken, "--no-cache", code=1, kind="test_run")
    _ = _json_cli(project, broken, "--collect-only", code=0, kind="collection")
    missing = _json_cli(project, "--failed", "--allow-empty", code=2, kind="error")
    assert_in("run", missing["error"]["message"].lower())

    _ = _json_cli(project, broken, code=1, kind="test_run")
    _ = _json_cli(project, clean, "--no-cache", code=0, kind="test_run")
    assert_eq(_names(_history(project)), ["test_broken"])

    _ = _json_cli(project, clean, code=0, kind="test_run")
    empty = _json_cli(project, "--failed", code=0, kind="test_run")
    assert_eq((empty["selected_tests"], _names(empty)), (0, []))
    listing = _history(project)
    assert_eq((listing["total_tests"], _names(listing)), (0, []))
    report = _cli(project, "--failed", code=0).stdout.lower()
    assert_in("no failed tests", report)


@test(mark="slow")
def test_failed_rejects_conflicting_options_even_with_valid_history() -> None:
    project = _project(_BASIC)
    _ = _json_cli(project, f"{_SUITE}::test_broken", code=1, kind="test_run")
    for conflict in (
        ("--failed",),
        (_SUITE,),
        ("--version",),
        ("--no-cache",),
        ("--update-benchmark-baseline", "baseline.json"),
    ):
        _ = _json_cli(project, "--failed", *conflict, code=2, kind="error")
    assert_eq(_names(_history(project)), ["test_broken"])


@test(mark="slow")
def test_failed_history_survives_incomplete_cli_commands() -> None:
    project = _project(_BASIC)
    clean = f"{_SUITE}::test_clean"
    _ = _json_cli(project, f"{_SUITE}::test_broken", code=1, kind="test_run")
    error = _json_cli(project, clean, "--junit-output", ".", code=2, kind="error")
    assert_in("JUnit", error["error"]["message"])
    error = _json_cli(
        project,
        clean,
        "--update-benchmark-baseline",
        f"{_SUITE}/baseline.json",
        code=2,
        kind="error",
    )
    assert_in("benchmark baseline", error["error"]["message"].lower())
    error = _json_cli(project, clean, f"{_SUITE}::test_interrupt", code=2, kind="error")
    assert_eq(error["error"]["category"], "interrupted")
    _ = _cli(project, "--version", code=0)
    assert_eq(_names(_history(project)), ["test_broken"])


@test(mark="slow")
def test_unusable_failure_cache_does_not_change_json_test_result() -> None:
    project = _project(_BASIC)
    _ = (project.parent / _CACHE_DIR).write_text("not a directory", encoding="utf-8")
    result = _json_cli(project, f"{_SUITE}::test_broken", code=1, kind="test_run")
    assert_eq(_names(result), ["test_broken"])
    error = _json_cli(project, "--failed", code=2, kind="error")
    assert_in("run snektest", error["error"]["message"].lower())


@test(mark="slow")
def test_dash_selector_can_be_copied_from_listings_and_results() -> None:
    project = _project(_BASIC)
    folder = project / "-suite"
    folder.mkdir()
    _ = (project / _SUITE).rename(folder / _SUITE)
    listing = _cli(project, "--collect-only", ".", code=0)
    selector = listing.stdout.splitlines()[0]
    result = _json_cli(project, selector, code=1, kind="test_run")
    assert_eq(result["tests"][0]["name"], selector)
    assert_eq(_history(project)["tests"][0]["name"], selector)


@test(mark="slow")
def test_failed_rebases_relative_selector_inside_delimited_cwd() -> None:
    if os.name != "posix":
        skip("Colons in directory names require POSIX")
    project = _project("""
        from snektest import cases, fail

        @cases
        def test_price(value: int) -> None:
            fail(str(value))

        test_price.case("row::one", 1)
    """)
    project = project.rename(project.with_name("price::100%"))
    sub = project / "sub"
    sub.mkdir()
    _ = _json_cli(project, _SUITE, code=1, kind="test_run")
    preview = _history(project, cwd=sub)
    assert_eq(preview["tests"][0]["name"], f"../{_SUITE}::test_price[row::one]")
    result = _json_cli(project, "--failed", "-n", "1", code=1, kind="test_run")
    assert_eq(_names(result), ["test_price[row::one]"])


@test(mark="slow")
def test_failed_rejects_rebase_exposing_reserved_delimiter() -> None:
    if os.name != "posix":
        skip("Colons in directory names require POSIX")
    project = _project(_BASIC)
    child = project / "nested::suite"
    child.mkdir()
    _ = (project / _SUITE).rename(child / _SUITE)
    _ = _cli(project, f"{_SUITE}::test_broken", cwd=child, code=1)
    _ = _cli(project, "--failed", "--allow-empty", code=2)
    assert_eq(_names(_history(project, cwd=child)), ["test_broken"])

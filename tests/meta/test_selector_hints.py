"""Selector corrections are advisory in the real CLI and in cached replay."""

lazy import json
lazy import os
lazy import subprocess
lazy import sys
lazy from base64 import b64encode
lazy from pathlib import Path
lazy from shlex import quote
lazy from shutil import which
lazy from textwrap import dedent
lazy from typing import Any

lazy from snektest import (
    assert_eq,
    assert_false,
    assert_in,
    cases,
    temporary_directory,
    test,
)

_WORKER = ("--workers", "1")
_MODULE = (sys.executable, "-m", "snektest")


def _project() -> Path:
    project = temporary_directory()
    _ = (project / "pyproject.toml").write_text("[tool.snektest]\n", encoding="utf-8")
    return project


def _run(project: Path, *argv: str, code: int) -> str:
    run = subprocess.run(
        argv,
        cwd=project,
        env={
            **os.environ,
            "COLUMNS": "50",
            "NO_COLOR": "1",
            "PYTHONIOENCODING": "utf-8",
            "XDG_CACHE_HOME": str(project / "cache"),
        },
        capture_output=True,
        encoding="utf-8",
        check=False,
        timeout=30,
    )
    assert_eq(run.returncode, code, msg=f"{argv!r}\n{run.stdout}{run.stderr}")
    return run.stdout


def _error(project: Path, *args: str, category: str = "collection") -> dict[str, Any]:
    document = json.loads(_run(project, *_MODULE, "--json-output", *args, code=2))
    assert_eq(
        (document["schema_version"], document["kind"], document["exit_code"]),
        (1, "error", 2),
    )
    error = document["error"]
    assert_eq(error["category"], category)
    return error


def _replay(project: Path, hint: str) -> str:
    # Paste the selector text verbatim, not a reconstruction of its quoting.
    if os.name == "nt":
        executable = sys.executable.replace("'", "''")
        script = (
            f"& '{executable}' -m snektest --no-cache --json-output {hint}\n"
            "exit $LASTEXITCODE"
        )
        return _run(
            project,
            which("pwsh") or "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-EncodedCommand",
            b64encode(script.encode("utf-16-le")).decode("ascii"),
            code=0,
        )
    return _run(
        project,
        "/bin/sh",
        "-c",
        f"{quote(sys.executable)} -m snektest --no-cache --json-output {hint}",
        code=0,
    )


@test(mark="slow")
def test_indexed_case_hint_survives_workers_and_can_be_pasted() -> None:
    project = _project()
    folder = project / "-inbox"
    folder.mkdir()
    suite = folder / "test_customer's $data.py"
    _ = suite.write_text(
        dedent("""
        from pathlib import Path
        from snektest import cases, test

        @test
        def test_kept() -> None:
            Path('kept-ran').touch()

        @cases
        def test_order(value: str) -> None:
            Path(value).touch()

        test_order.case("buyer's $order; first", "corrected-ran")
        test_order.case("another order", "unrelated-ran")
        """),
        encoding="utf-8",
    )
    path = suite.relative_to(project)
    first = f"./{path}::test_kept"
    missing = f"./{path}::test_order[buyer's $odrer; first]"
    args = ("--no-cache", "--allow-empty", first, missing)
    local = _error(project, *args)
    worker = _error(project, *_WORKER, *args)
    assert_eq(local["type"], "CollectionError")
    assert_in("No parameterized case `buyer's $odrer; first`", local["message"])
    assert_eq(
        (worker["type"], worker["message"], worker["notes"]),
        (local["type"], local["message"], local["notes"]),
    )
    assert_eq(len(local["notes"]), 1)
    report = _run(project, *_MODULE, *_WORKER, *args, code=2)
    notes = [
        line.strip()
        for line in report.splitlines()
        if line.strip().startswith("Did you mean: ")
    ]
    assert_eq(notes, local["notes"])
    assert_eq(list(project.glob("*-ran")), [])

    rerun = json.loads(_replay(project, notes[0].removeprefix("Did you mean: ")))
    assert_eq(
        [row["name"] for row in rerun["tests"]],
        [f"{path}::test_order[buyer's $order; first]"],
    )
    assert_eq(sorted(p.name for p in project.glob("*-ran")), ["corrected-ran"])


@test(mark="slow")
def test_stale_failed_selector_only_hints_exact_replay_shape() -> None:
    project = _project()
    suite = project / "test_history.py"
    kept = dedent("""
        from pathlib import Path
        from snektest import cases, fail, test

        @test(mark="fast")
        def test_kept() -> None:
            Path('ran').touch()
            fail('keep this failure')
        """)
    old = dedent("""
        @test
        def test_choose() -> None:
            Path('ran').touch()
            fail('saved before rename')
        """)
    _ = suite.write_text(kept + old, encoding="utf-8")
    _ = _run(project, *_MODULE, suite.name, code=1)
    marker = project / "ran"
    marker.unlink()
    _ = suite.write_text(
        kept
        + old.replace("test_choose", "test_chooses")
        + dedent("""
        @cases
        def test_chooze(value: str) -> None:
            Path(value).touch()

        test_chooze.case('different invocation shape', 'ran')
        """),
        encoding="utf-8",
    )

    # A successful uncached run must not erase the still-stale history.
    _ = _run(project, *_MODULE, "--no-cache", f"{suite.name}::test_chooze", code=0)
    marker.unlink()
    conflict = _error(project, "--failed", "--no-cache", category="usage")
    assert_in("Cannot combine --failed with --no-cache", conflict["message"])
    assert_eq(conflict["notes"], [])
    stale = _error(
        project, *_WORKER, "--failed", "--allow-empty", "--mark", "fast", "-k", "kept"
    )
    assert_in("No test named `test_choose`", stale["message"])
    assert_eq(len(stale["notes"]), 1)
    assert_in("test_history.py::test_chooses", stale["notes"][0])
    assert_false(marker.exists())


@cases(mark="slow")
def test_empty_narrowing_is_not_a_selector_miss(
    options: tuple[str, ...],
    message: str,
) -> None:
    project = _project()
    suite = project / "test_selection.py"
    _ = suite.write_text(
        dedent("""
        from pathlib import Path
        from snektest import test

        @test(mark="fast")
        def test_selected() -> None:
            Path('ran').touch()
        """),
        encoding="utf-8",
    )
    error = _error(project, "--no-cache", *options, f"{suite.name}::test_selected")
    assert_eq(error["type"], "EmptyCollectionError")
    assert_eq(error["message"], message)
    assert_eq(error["notes"], [])
    assert_false((project / "ran").exists())


test_empty_narrowing_is_not_a_selector_miss.case(
    "marker-local",
    ("--mark", "slow"),
    "No tests selected for filter `test_selection.py::test_selected`",
)
test_empty_narrowing_is_not_a_selector_miss.case(
    "marker-keyword-worker",
    (*_WORKER, "--mark", "slow", "-k", "selected"),
    "No tests selected by keyword expression 'selected' and marker 'slow'",
)

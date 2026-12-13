"""Exercise occurrence ordering through the standalone consumer CLI."""

lazy import json
lazy import os
lazy import random
lazy import subprocess
lazy import sys
lazy from pathlib import Path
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


def _write(root: Path, name: str, source: str) -> None:
    _ = (root / name).write_text(dedent(source).lstrip(), encoding="utf-8")


def _cli(root: Path, *args: str, code: int = 0) -> str:
    result = subprocess.run(
        [sys.executable, "-m", "snektest", *args],
        cwd=root,
        env={
            **os.environ,
            "XDG_CACHE_HOME": str(root / ".cache"),
            "PYTHONIOENCODING": "utf-8",
        },
        capture_output=True,
        encoding="utf-8",
        check=False,
        timeout=15,
    )
    assert_eq(result.returncode, code, msg=result.stdout + result.stderr)
    return result.stdout


def _document(
    root: Path, *args: str, kind: str, code: int = 0, explicit: bool = True
) -> dict[str, Any]:
    flags = ("--json-output",) if explicit else ()
    document = json.loads(_cli(root, *flags, *args, code=code))
    assert_eq(
        (document["schema_version"], document["kind"], document["exit_code"]),
        (1, kind, code),
    )
    return document


def _names(document: dict[str, Any]) -> list[str]:
    return [entry["name"] for entry in document["tests"]]


def _project() -> tuple[Path, str, list[str]]:
    root = temporary_directory()
    suite = root / "suite"
    suite.mkdir()
    _write(root, "pyproject.toml", '[tool.snektest]\ntest_paths = ["suite"]\n')
    _write(
        suite,
        "test_a.py",
        """
        import random
        from pathlib import Path

        import anyio
        import sniffio
        from snektest import assert_eq, cases, test

        print("import A")
        Path("imported").touch()

        @cases(mark="fast", mutex="shared")
        async def test_work(row: str) -> None:
            assert_eq(random.getstate(), random.Random(12345).getstate())
            Path("ran").touch()
            await anyio.sleep(0)
            print(f"{sniffio.current_async_library()}:{row}")

        for row in ("red", "drop", "blue"):
            test_work.case(row, row)

        @test(mark="slow")
        def test_work_slow() -> None:
            raise RuntimeError("wrong marker")
        """,
    )
    _write(
        suite,
        "test_z.py",
        """
        import random
        from snektest import assert_eq, test

        print("import Z")
        # Set the application's RNG state immediately before plan ordering.
        random.seed(12345)

        @test(mark="fast")
        def test_work_last() -> None:
            assert_eq(random.getstate(), random.Random(12345).getstate())
            print("last")
        """,
    )
    target = suite / "test_a.py"
    alias = root / "test_alias.py"
    try:
        alias.symlink_to(target)
    except OSError:
        # Absolute discovery spelling also exercises canonical identity on hosts
        # where symlink creation requires privileges.
        alias = target
    else:
        alias = Path(alias.name)
    alias_selector = f"{alias}::test_work[blue]"
    selected = [
        f"{target.relative_to(root)}::test_work[red]",
        f"{target.relative_to(root)}::test_work[blue]",
        f"{Path('suite/test_z.py')}::test_work_last",
        alias_selector,
        alias_selector,
    ]
    return root, alias_selector, selected


def _selection(alias: str) -> tuple[str, ...]:
    return ("suite", alias, alias, "-k", "work and not drop", "--mark", "fast")


@test(mark="slow")
def test_reverse_plain_and_verbose_previews() -> None:
    root, alias, selected = _project()
    args = ("--collect-only", *_selection(alias))
    expected = list(reversed(selected))
    plain = _cli(root, "--reverse", *args).splitlines()
    assert_eq(plain, [*expected, "5 tests collected"])
    verbose = _cli(root, "--reverse", "-v", *args).splitlines()
    assert_eq([line for line in verbose if "::" in line], expected)
    assert_in("  mark=fast  mutex=shared", verbose)
    assert_eq(len({line for line in verbose if line.startswith("  Test: ")}), 2)
    case_sites = [line for line in verbose if line.startswith("  Case: ")]
    assert_eq(len(case_sites), 4)
    assert_eq(len(set(case_sites)), 1)  # all rows came from the same registration loop
    assert_false((root / "ran").exists())


@cases(mark="slow")
def test_shuffle_filters_then_orders_occurrences(backend: str, seed_arg: str) -> None:
    root, alias, selected = _project()
    expected = selected.copy()
    random.Random(int(seed_arg.lstrip("0") or "0")).shuffle(expected)
    args = (
        "--shuffle",
        seed_arg,
        *_selection(alias),
        "--backend",
        backend,
        "--no-cache",
    )
    preview = _document(root, "--collect-only", "-v", *args, kind="collection")
    assert_eq(preview["collection_output"], "import A\nimport Z\n")
    assert_eq(
        preview["tests"], [{"name": name, "markers": ["fast"]} for name in expected]
    )
    assert_false((root / "ran").exists())

    run = _document(root, "--progress-output", "progress.jsonl", *args, kind="test_run")
    assert_eq(run["collection_output"], preview["collection_output"])
    assert_eq(_names(run), expected)
    assert_eq(
        [row["captured_output"].strip() for row in run["tests"]],
        [
            "last"
            if name.endswith("::test_work_last")
            else f"{backend}:{name.rsplit('[', 1)[1][:-1]}"
            for name in expected
        ],
    )
    records = [
        json.loads(line)
        for line in (root / "progress.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert_eq(sum(row["event"] == "collection_started" for row in records), 1)
    assert_eq(
        [
            (row["ordinal"], row["selector"], row["attempt"])
            for row in records
            if row["event"] == "test_started"
        ],
        [(ordinal, name, 1) for ordinal, name in enumerate(expected)],
    )


test_shuffle_filters_then_orders_occurrences.case(
    "asyncio", "asyncio", "0" * 5000 + "4294967295"
)
test_shuffle_filters_then_orders_occurrences.case("trio", "trio", "0")


@test(mark="slow")
def test_reverse_fail_fast_and_failure_history() -> None:
    root = temporary_directory()
    _write(root, "pyproject.toml", "[tool.snektest]\n")
    _write(
        root,
        "test_history.py",
        """
        from pathlib import Path
        from snektest import cases, fail, test

        Path("imported").touch()

        @test
        def test_clean() -> None:
            Path("ran-clean").touch()

        @cases
        def test_broken(label: str) -> None:
            Path(f"ran-{label}").touch()
            fail(label)

        test_broken.case("first", "first")
        test_broken.case("last", "last")
        """,
    )
    clean = "test_history.py::test_clean"
    first = "test_history.py::test_broken[first]"
    last = "test_history.py::test_broken[last]"
    args = ("--reverse", "test_history.py", first)
    failed = ("--failed", "--collect-only")
    run = _document(root, *args, kind="test_run", code=1)
    assert_eq(_names(run), [first, last, first, clean])
    (root / "imported").unlink()
    error = _document(root, "--failed", "--reverse", kind="error", code=2)["error"]
    assert_eq(error["category"], "usage")
    assert_false((root / "imported").exists())
    assert_eq(_names(_document(root, *failed, kind="collection")), [first, last, first])
    for marker in root.glob("ran-*"):
        marker.unlink()

    stopped = _document(
        root, *args, "--fail-fast", "--no-cache", kind="test_run", code=1
    )
    assert_eq((stopped["selected_tests"], stopped["stopped_early"]), (4, True))
    assert_eq(_names(stopped), [first])
    assert_eq({marker.name for marker in root.glob("ran-*")}, {"ran-first"})
    assert_eq(_names(_document(root, *failed, kind="collection")), [first, last, first])
    assert_eq(
        _names(_document(root, *args, "--fail-fast", kind="test_run", code=1)), [first]
    )
    assert_eq(_names(_document(root, *failed, kind="collection")), [first])


@cases(mark="slow")
def test_order_usage_errors_precede_imports(args: tuple[str, ...]) -> None:
    root, _, _ = _project()
    # Configured JSON, not an explicit flag, is compatible with info actions.
    _write(
        root,
        "pyproject.toml",
        '[tool.snektest]\ntest_paths = ["suite"]\njson_output = true\n',
    )
    error = _document(root, *args, kind="error", code=2, explicit=False)["error"]
    assert_eq(error["category"], "usage")
    assert_false((root / "imported").exists())


test_order_usage_errors_precede_imports.case("missing-seed", ("--shuffle",))
test_order_usage_errors_precede_imports.case(
    "non-ascii-seed", ("--shuffle", "\uff11\uff12")
)
test_order_usage_errors_precede_imports.case("huge-seed", ("--shuffle", "9" * 5000))
test_order_usage_errors_precede_imports.case(
    "repeated-reverse", ("--reverse", "--reverse")
)
test_order_usage_errors_precede_imports.case(
    "repeated-shuffle", ("--shuffle", "0", "--shuffle", "1")
)
test_order_usage_errors_precede_imports.case("mixed", ("--reverse", "--shuffle", "0"))
test_order_usage_errors_precede_imports.case(
    "worker-one", ("--reverse", "--workers", "1")
)
test_order_usage_errors_precede_imports.case(
    "worker-auto", ("-n", "auto", "--shuffle", "0")
)
test_order_usage_errors_precede_imports.case("info", ("--version", "--shuffle", "0"))


@test(mark="slow")
def test_order_cannot_hide_a_stale_selector() -> None:
    root, _, _ = _project()
    stale = f"{Path('suite/test_a.py')}::test_work[stale]"
    args = (
        "suite",
        "-k",
        "nonmatching",
        "--allow-empty",
        "--reverse",
        "--collect-only",
    )
    error = _document(root, *args, stale, kind="error", code=2)
    assert_eq(error["error"]["category"], "collection")
    assert_in("No parameterized case `stale`", error["error"]["message"])
    assert_eq(error["collection_output"], "import A\nimport Z\n")
    assert_eq(_names(_document(root, *args, kind="collection")), [])
    assert_false((root / "ran").exists())

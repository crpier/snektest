"""Assertion statement semantics across real collection and reporting paths."""

import json
import subprocess
import sys
from textwrap import dedent

from snektest import (
    CollectionError,
    assert_eq,
    assert_in,
    assert_not_in,
    assert_raises,
    cases,
    test,
)
from snektest.cli import run_tests_programmatic
from snektest.models import FilterItem
from testutils.fixtures import tmp_dir_fixture
from testutils.helpers import create_test_file, run_test_subprocess

_MODES = (
    ("local", ()),
    ("workers", ("-n", "2")),
)


@cases(mark="slow")
def test_statement_diagnostics(args: tuple[str, ...]) -> None:
    directory = tmp_dir_fixture()
    report = directory / "results.xml"
    path = create_test_file(
        directory,
        dedent("""
        from snektest import test

        async def read():
            return {"ids": [5, 37]}

        @test()
        async def delivery():
            assert await read() == {"ids": [5, 63]}, "delivery mismatch"

        @test()
        def wire():
            assert b"x" * 300 + b"a" == b"x" * 300 + b"b"

        @test()
        def predicate():
            assert all(i > 1 for i in [3, 0]), "positive"

        @test(xfail="known defect")
        def known():
            assert 0 < 5 < 3

        @test(xfail="not an expected failure")
        def explicit():
            raise AssertionError("implementation invariant")
    """),
    )
    result = run_test_subprocess(path, *args, "--junit-output", str(report), timeout=20)
    assert_eq(result["returncode"], 1, msg=result["stdout"])
    assert_eq(result["failed"], 3)
    assert_eq(result["expected_failures"], 1)
    assert_eq(result["errors"], 1)
    cases = result["tests"]
    failure = cases[0]["exception"]
    assert_eq(failure["qualified_type"], "snektest.models.AssertionFailure")
    assert_in("delivery mismatch", failure["message"])
    assert_in("assert await read() ==", failure["message"])
    assert_in("$['ids'][1]", failure["message"])
    assert_in("37 != 63", failure["message"])
    assert_in("byte offset 300", cases[1]["exception"]["message"])
    assert_in("assert all(", cases[2]["exception"]["message"])
    assert_in("Comparison failed: 5 < 3", cases[3]["exception"]["message"])
    assert_eq(cases[4]["exception"]["qualified_type"], "AssertionError")
    assert_in("37 != 63", report.read_text())
    if not args:
        console = subprocess.run(
            [sys.executable, "-m", "snektest", str(path)],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        assert_eq(console.returncode, 1)
        assert_in("line 9, in delivery", console.stdout)
        assert_in("37 != 63", console.stdout)
        assert_not_in("assertion_rewrite.py", console.stdout)


@cases(mark="slow")
def test_nested_chain_traceback_locations(args: tuple[str, ...]) -> None:
    path = create_test_file(
        tmp_dir_fixture(),
        dedent("""
        from snektest import cases

        @cases
        def chained(divisor):
            match divisor:
                case 0 | 1:
                    assert (
                        0
                        < 5
                        < (3 // divisor)
                    )

        chained.case("false-link", 1)
        chained.case("operand-error", 0)
        """),
    )
    result = run_test_subprocess(path, *args, timeout=20)
    assert_eq(result["returncode"], 1, msg=result["stdout"])
    assert_eq(result["failed"], 1)
    assert_eq(result["errors"], 1)
    failure, error = (case["exception"] for case in result["tests"])
    assert_in("Comparison failed: 5 < 3", failure["message"])
    assert_eq(failure["traceback"][-1]["line"], 8)
    assert_eq(error["qualified_type"], "ZeroDivisionError")
    assert_eq(error["traceback"][-1]["line"], 11)


for _args_id, _args in _MODES:
    test_statement_diagnostics.case(_args_id, _args)
    test_nested_chain_traceback_locations.case(_args_id, _args)


@test(mark="slow")
def test_statement_evaluation_and_safe_inspection() -> None:
    path = create_test_file(
        tmp_dir_fixture(),
        dedent("""
        from snektest import AssertionFailure, assert_eq, assert_raises, test

        calls = []
        def record(value):
            calls.append(value)
            return value

        async def read(value):
            return record(value)

        @test()
        async def order():
            assert 1 < (n := await read(2)) < record(3), record("unused")
            assert n == 2
            with assert_raises(AssertionFailure, match="bad range"):
                assert record(5) < await read(4) < record(6), record("bad range")
            with assert_raises(AssertionFailure):
                assert record(0) < await read(3) < record(1) < record(9)
            assert record(7) or await read(8)
            with assert_raises(AssertionFailure):
                assert record(0) and await read(9)
            assert_eq(calls, [2, 3, 5, 4, "bad range", 0, 3, 1, 7, 0])

        class Odd:
            def __repr__(self):
                raise RuntimeError("no repr")
            def __ne__(self, other):
                raise RuntimeError("wrong operator")
            def __eq__(self, other):
                record("eq")
                return self
            def __bool__(self):
                return record(False)

        @test()
        def hooks():
            calls.clear()
            with assert_raises(AssertionFailure, match="<Odd>"):
                assert Odd() == 1, Odd()
            with assert_raises(AssertionFailure, match="<Odd>"):
                assert Odd() is None
            assert_eq(calls, ["eq", False])
            with assert_raises(ZeroDivisionError):
                assert 1 / 0 == record(9)
            with assert_raises(ZeroDivisionError):
                assert False, 1 / 0
            assert_eq(calls, ["eq", False])
    """),
    )
    result = run_test_subprocess(path)
    assert_eq(result["passed"], 2, msg=result["stdout"])


@test(mark="slow")
def test_statement_source_ranges_and_bounds() -> None:
    directory = tmp_dir_fixture()
    path = directory / "test_source.py"
    source = dedent("""
        # coding: latin-1
        from enum import Enum
        from snektest import test

        class Color(Enum):
            RED = 1
            assert RED == 1

        @test()
        def accented():
            café = "é"; assert café not in (
                "ø", "é",
            )

        @test()
        def bounded():
            assert "LONG" == "other", "x" * 99999

        @test()
        def long_chain():
            assert 0 < 1 < 2 < 3 < 4 < 5 < 6 < 7 < 8 < 9 < 1
    """).replace("LONG", "ü" * 1000)
    path.write_bytes(source.encode("latin-1"))
    result = run_test_subprocess(path)
    assert_eq(result["failed"], 3, msg=result["stdout"])
    first, second, third = (case["exception"]["message"] for case in result["tests"])
    assert_in("assert café not in (", first)
    assert_in('"ø", "é",', first)
    assert_in("Comparison failed:", first)
    assert_in("[diagnostic truncated]", second)
    assert_in("First difference", second)
    assert_not_in("ü" * 500, second)
    assert_in("assert 0 < 1", third)
    assert_not_in("Comparison failed:", third)


@test(mark="medium")
async def test_relative_import_before_collection_and_fresh_runs() -> None:
    package = tmp_dir_fixture() / "suite"
    package.mkdir()
    (package / "__init__.py").write_text("from . import test_sibling\n")
    (package / "application.py").write_text(
        "def check(): assert False, 'application'\n"
    )
    path = create_test_file(
        package,
        dedent("""
        from snektest import test
        from .application import check

        @test()
        def local():
            assert 1 == 2

        @test(xfail="must stay an error")
        def external():
            check()
    """),
        name="test_sibling",
    )
    before = tuple(sys.meta_path)
    result = await run_tests_programmatic([FilterItem(str(path))])
    assert_eq(result.failed, 1)
    assert_eq(result.errors, 1)
    path.write_text(path.read_text().replace("1 == 2", "1 == 1"))
    other = await run_tests_programmatic([FilterItem(str(path))])
    assert_eq(other.passed, 1)
    assert_eq(other.errors, 1)
    assert_eq(tuple(sys.meta_path), before)

    path.write_text("raise ValueError('import failed')\\n")
    with assert_raises(CollectionError):
        _ = await run_tests_programmatic([FilterItem(str(path))])
    assert_eq(tuple(sys.meta_path), before)


@cases(mark="slow")
def test_optimized_python_cannot_skip_assertions(args: tuple[str, ...]) -> None:
    directory = tmp_dir_fixture()
    marker = directory / "imported"
    path = create_test_file(
        directory,
        dedent(f"""
        from pathlib import Path
        from snektest import test
        Path({str(marker)!r}).touch()
        @test()
        def example():
            assert False
    """),
    )
    completed = subprocess.run(
        [sys.executable, "-O", "-m", "snektest", "--json-output", *args, str(path)],
        capture_output=True,
        check=False,
        text=True,
        timeout=20,
    )
    assert_eq(completed.returncode, 2, msg=completed.stdout + completed.stderr)
    assert_eq(json.loads(completed.stdout)["exit_code"], 2)
    assert_in("-O", completed.stdout)
    assert_eq(marker.exists(), False)


for _args_id, _args in _MODES:
    test_optimized_python_cannot_skip_assertions.case(_args_id, _args)

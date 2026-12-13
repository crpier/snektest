"""Direct native coroutine truth checks through real CLI collection."""

lazy import json
lazy import subprocess
lazy import sys
lazy from textwrap import dedent

lazy from snektest import assert_eq, assert_in, cases
lazy from testutils.fixtures import tmp_dir_fixture
lazy from testutils.helpers import create_test_file, run_test_subprocess


@cases(mark="slow")
def test_coroutine_conditions(args: tuple[str, ...]) -> None:
    source = dedent("""
        from types import SimpleNamespace
        from snektest import test

        async def allowed():
            return False

        @test(xfail="should not hide a missing await")
        def direct():
            assert allowed(), 1 / 0  # rejected

        @test
        async def by_name():
            pending = allowed()
            try:
                assert pending  # rejected
            finally:
                await pending

        @test
        async def attribute():
            check = SimpleNamespace(pending=allowed())
            try:
                assert check.pending  # rejected
            finally:
                await check.pending

        @test
        async def subscript():
            checks = [allowed()]
            try:
                assert (  # rejected
                    True and checks[0] and 1 / 0
                ), 1 / 0
            finally:
                await checks[0]

        @test
        async def awaited():
            pending = allowed()

            async def outer():
                return pending

            try:
                assert await outer()  # rejected
            finally:
                await pending
    """)
    path = create_test_file(tmp_dir_fixture(), source)
    completed = subprocess.run(
        [
            sys.executable,
            "-W",
            "ignore::RuntimeWarning",
            "-m",
            "snektest",
            "--no-cache",
            "--json-output",
            "-s",
            *args,
            str(path),
            f"{path}::direct",
        ],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert_eq(completed.returncode, 1, msg=completed.stdout + completed.stderr)
    result = json.loads(completed.stdout)
    assert_eq(result["errors"], 6, msg=completed.stdout)
    assert_eq(result["expected_failures"], 0)
    lines = [i for i, line in enumerate(source.splitlines(), 1) if "# rejected" in line]
    for case, line_number in zip(result["tests"], [*lines, lines[0]], strict=True):
        error = case["exception"]
        assert_eq(case["status"], "error")
        assert_eq(error["qualified_type"], "TypeError")
        assert_in("coroutine", error["message"])
        assert_in("await", error["message"])
        assert_eq(error["traceback"][-1]["line"], line_number)
        assert_eq(error["traceback"][-1]["file"], str(path.resolve()))


@cases(mark="slow")
def test_coroutine_assertion_controls(args: tuple[str, ...]) -> None:
    path = create_test_file(
        tmp_dir_fixture(),
        dedent("""
        from traceback import extract_tb
        from types import CoroutineType
        from snektest import AssertionFailure, assert_eq, assert_raises, test

        @test
        async def borrowed_and_out_of_scope():
            async def allowed():
                return True

            pending = allowed()
            calls = []

            def borrow():
                calls.append("borrow")
                return pending

            with assert_raises(TypeError, match="coroutine.*await"):
                assert borrow(), 1 / 0
            assert_eq(calls, ["borrow"])
            borrow()  # expression statements retain their normal semantics
            assert pending or 1 / 0
            with assert_raises(AssertionFailure):
                assert not pending
            assert True and (pending or 1 / 0)
            assert True and True and True and True and True and True and True and True and pending

            class Comparison:
                def __eq__(self, other):
                    return pending

            assert Comparison() == 1
            assert await pending

        @test
        async def truthiness():
            calls = []

            class Awaitable:
                @property
                def __class__(self):
                    return CoroutineType

                def __bool__(self):
                    calls.append("bool")
                    return True

                def __await__(self):
                    if False:
                        yield
                    return False

            def produce():
                calls.append("produce")
                return Awaitable()

            def message():
                calls.append("message")
                return "context"

            assert produce() and produce(), 1 / 0
            with assert_raises(AssertionFailure, match="context"):
                assert False and produce(), message()
            with assert_raises(AssertionFailure):
                assert await produce()
            assert_eq(calls, ["produce", "bool", "produce", "bool", "message", "produce"])

        @test
        def predicate_errors():
            class InvalidTruth:
                def __bool__(self):
                    return None

            with assert_raises(TypeError) as caught:
                assert (
                    InvalidTruth()  # Original truth conversion site.
                ), 1 / 0
            frame = extract_tb(caught.exception.__traceback__)[-1]
            assert_eq(frame.line, "InvalidTruth()  # Original truth conversion site.")

            with assert_raises(ZeroDivisionError):
                assert InvalidTruth(1 / 0), "not evaluated"
    """),
    )
    result = run_test_subprocess(path, *args, "--no-cache", timeout=20)
    assert_eq(result["returncode"], 0, msg=result["stdout"])
    assert_eq(result["passed"], 3)


for _mode, _args in (("local", ()), ("workers", ("-n", "2"))):
    test_coroutine_conditions.case(_mode, _args)
    test_coroutine_assertion_controls.case(_mode, _args)

"""Meta tests for the global --timeout flag, run end-to-end via subprocess."""

lazy import os
lazy import subprocess
lazy import sys
lazy from pathlib import Path
lazy from textwrap import dedent
lazy from xml.etree import ElementTree

lazy from snektest import cases, test
lazy from snektest.assertions import assert_eq, assert_in, assert_is_not_none
lazy from testutils.fixtures import tmp_dir_fixture
lazy from testutils.helpers import create_test_file, run_test_subprocess


@test()
async def test_timeout_reports_hanging_async_test_as_error() -> None:
    """A test that hangs on an await is reported as an error, not left to wedge."""
    tmp_dir = tmp_dir_fixture()

    test_file = create_test_file(
        tmp_dir,
        dedent("""
            import asyncio
            from snektest import test

            @test()
            async def test_hangs() -> None:
                await asyncio.sleep(10)
        """),
    )

    result = run_test_subprocess(test_file, "--timeout", "0.05")

    assert_eq(result["passed"], 0)
    assert_eq(result["failed"], 0)
    assert_eq(result["errors"], 1)
    assert_eq(result["returncode"], 1)
    assert_eq(result["tests"][0]["exception"]["type"], "TestTimeoutError")


@test()
async def test_timeout_lets_fast_async_test_pass() -> None:
    """A test that finishes within the timeout passes normally."""
    tmp_dir = tmp_dir_fixture()

    test_file = create_test_file(
        tmp_dir,
        dedent("""
            import asyncio
            from snektest import test

            @test()
            async def test_quick() -> None:
                await asyncio.sleep(0)
        """),
    )

    result = run_test_subprocess(test_file, "--timeout", "5")

    assert_eq(result["passed"], 1)
    assert_eq(result["errors"], 0)
    assert_eq(result["returncode"], 0)


def _timeout_package(directory: Path) -> tuple[Path, Path]:
    _ = (directory / "__init__.py").write_text("", encoding="utf-8")
    helper_file = create_test_file(
        directory,
        dedent("""\
            import anyio

            async def wait_for_response() -> None:
                await anyio.sleep_forever()
        """),
        name="helper",
    )
    test_file = create_test_file(
        directory,
        dedent("""\
            import anyio
            from collections.abc import AsyncGenerator
            from snektest import fixture, test
            from .helper import wait_for_response

            @fixture
            async def connection() -> AsyncGenerator[None]:
                yield None
                await anyio.sleep(0)
                print("connection closed")

            @test
            async def test_waits() -> None:
                await connection()
                await wait_for_response()

            @test
            async def test_application_timeout() -> None:
                try:
                    await wait_for_response()
                except anyio.get_cancelled_exc_class():
                    raise TimeoutError("application timeout after cancellation") from None
        """),
    )
    return test_file, helper_file


@cases(mark="slow")
def test_timeout_reports_real_await_chain(
    backend: str, workers: tuple[str, ...]
) -> None:
    directory = tmp_dir_fixture().resolve()
    test_file, helper_file = _timeout_package(directory)
    args = ("--backend", backend, "--timeout", "2" if workers else "0.1", *workers)
    junit = directory / "results.xml"
    result = run_test_subprocess(
        test_file, *args, "--junit-output", str(junit), timeout=15
    )

    assert_eq(result["schema_version"], 1)
    assert_eq((result["returncode"], result["errors"], result["failed"]), (1, 2, 0))
    deadline, application = result["tests"]
    assert_eq(deadline["exception"]["type"], "TestTimeoutError")
    assert_eq(deadline["exception"]["cause"], None)
    assert_eq(deadline["fixture_teardown_output"], "connection closed\n")
    assert_eq(result["fixture_teardown_failed"], 0)
    assert_eq(
        deadline["exception"]["traceback"][:2],
        [
            {
                "file": str(test_file),
                "function": "test_waits",
                "line": 15,
                "source": "    await wait_for_response()",
            },
            {
                "file": str(helper_file),
                "function": "wait_for_response",
                "line": 4,
                "source": "    await anyio.sleep_forever()",
            },
        ],
    )
    assert_eq(application["exception"]["type"], "TimeoutError")
    assert_eq(
        application["exception"]["message"], "application timeout after cancellation"
    )

    console = subprocess.run(
        [sys.executable, "-m", "snektest", *args, f"{test_file}::test_waits"],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert_eq(console.returncode, 1, msg=console.stdout + console.stderr)
    suite = ElementTree.parse(junit).getroot()  # noqa: S314 -- this test wrote the report
    xml_error = assert_is_not_none(suite.find(".//error"))
    for report in (console.stdout, assert_is_not_none(xml_error.text)):
        assert_in(f'File "{test_file}", line 15, in test_waits', report)
        assert_in(f'File "{helper_file}", line 4, in wait_for_response', report)
        assert_in("await wait_for_response()", report)
        assert_in("await anyio.sleep_forever()", report)
        assert_in("TestTimeoutError", report)


test_timeout_reports_real_await_chain.case("asyncio-local", "asyncio", ())
test_timeout_reports_real_await_chain.case(
    "asyncio-worker", "asyncio", ("--workers", "1")
)
test_timeout_reports_real_await_chain.case("trio-local", "trio", ())
test_timeout_reports_real_await_chain.case("trio-worker", "trio", ("--workers", "1"))


@cases(mark="slow")
def test_timeout_pdb_prefers_test_file(backend: str) -> None:
    test_file, _ = _timeout_package(tmp_dir_fixture().resolve())
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "snektest",
            "--backend",
            backend,
            "--timeout",
            "0.1",
            "--pdb",
            f"{test_file}::test_waits",
        ],
        input="c\n",
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    output = result.stdout + result.stderr
    assert_eq(result.returncode, 1, msg=output)
    assert_in(
        os.path.normcase(f"> {test_file}(15)test_waits()"), os.path.normcase(output)
    )
    assert_in("-> await wait_for_response()", output)


test_timeout_pdb_prefers_test_file.case("asyncio", "asyncio")
test_timeout_pdb_prefers_test_file.case("trio", "trio")

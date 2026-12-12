"""Fixture setup provenance follows the reported raise, not the exception object."""

import subprocess
import sys
from itertools import pairwise
from textwrap import dedent
from xml.etree import ElementTree

from snektest import (
    assert_eq,
    assert_in,
    assert_is_not_none,
    assert_lt,
    assert_not_in,
    cases,
    temporary_directory,
    test,
)
from testutils.helpers import create_test_file, run_test_subprocess


@cases(mark="slow")
def test_fixture_setup_chain_in_reports(workers: int | None, backend: str) -> None:
    directory = temporary_directory()
    consumer = create_test_file(
        directory,
        dedent("""
            from collections.abc import AsyncGenerator, Generator
            from snektest import assert_eq, assert_is, assert_raises, fixture, test

            saved = RuntimeError("reused error")
            saved.add_note("application note")

            @fixture(scope="session")
            async def catalog() -> AsyncGenerator[str]:
                yield read_catalog()

            def read_catalog() -> str:
                try:
                    return {}["catalog"]
                except KeyError as cause:
                    raise saved from cause

            @fixture
            async def featured() -> AsyncGenerator[str]:
                yield await catalog()

            @fixture
            async def retry() -> AsyncGenerator[str]:
                yield reopen()

            @fixture
            def reopen() -> Generator[str]:
                raise saved
                yield "unreachable"

            @fixture
            def short() -> Generator[str]:
                yield "value"

            @fixture(scope="session")
            def wrong_scope() -> Generator[str]:
                yield short()

            @fixture
            def teardown() -> Generator[str]:
                yield "value"
                raise saved

            @test
            async def test_report() -> None:
                _ = await featured()

            @test
            async def test_reuse_outside_setup() -> None:
                with assert_raises(RuntimeError) as caught:
                    _ = await featured()
                assert_is(caught.exception, saved)
                assert_eq(saved.__notes__, ["application note"])
                raise saved

            @test
            async def test_reuse_in_setup() -> None:
                with assert_raises(RuntimeError):
                    _ = await featured()
                _ = await retry()

            @test
            def test_invalid_scope() -> None:
                _ = wrong_scope()

            @test
            async def test_teardown_only() -> None:
                with assert_raises(RuntimeError):
                    _ = await featured()
                _ = teardown()
        """),
    )
    worker_args = [] if workers is None else ["--workers", str(workers)]
    cli_args = [*worker_args, "--backend", backend]
    result = run_test_subprocess(consumer, *cli_args, timeout=15)
    assert_eq(result["returncode"], 1)
    assert_eq(result["errors"], 4)
    chain = "Fixture setup: featured (function) -> catalog (session)"
    reported, outside, retry, scope, teardown = result["tests"]
    for item in (reported, outside, retry):
        assert_eq(item["exception"]["type"], "RuntimeError")
    assert_eq(reported["exception"]["cause"]["type"], "KeyError")
    assert_eq(reported["exception"]["notes"], ["application note", chain])
    assert_eq(outside["exception"]["notes"], ["application note"])
    assert_eq(
        retry["exception"]["notes"],
        ["application note", "Fixture setup: retry (function) -> reopen (function)"],
    )
    assert_in("cannot depend on function", scope["exception"]["message"])
    assert_eq(
        scope["exception"]["notes"],
        ["Fixture setup: wrong_scope (session) -> short (function)"],
    )
    assert_eq(
        teardown["fixture_teardown_failures"][0]["exception"]["notes"],
        ["application note"],
    )

    junit = directory / "fixtures.xml"
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "snektest",
            *cli_args,
            "--junit-output",
            str(junit),
            str(consumer),
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert_eq(completed.returncode, 1)
    assert_eq(completed.stdout.count(chain), 1)
    xml = ElementTree.fromstring(junit.read_text(encoding="utf-8"))  # noqa: S314 -- this test wrote the report
    assert_in(chain, assert_is_not_none(xml.findtext(".//error")))


test_fixture_setup_chain_in_reports.case("local", None, "asyncio")
test_fixture_setup_chain_in_reports.case("worker", 1, "asyncio")
test_fixture_setup_chain_in_reports.case("trio", None, "trio")


@test(mark="slow")
def test_fixture_setup_chain_bounds_names_and_depth() -> None:
    names = ["outer_" + "x" * 100, *(f"level_{n}" for n in range(13))]
    declarations = ["from snektest import fixture, test"]
    for name, dependency in pairwise(names):
        declarations.append(f"@fixture\ndef {name}():\n    yield {dependency}()")
    declarations.extend(
        [
            f"@fixture\ndef {names[-1]}():\n    raise ValueError('bad setup')\n    yield",
            f"@test\ndef test_deep_setup():\n    {names[0]}()",
        ]
    )
    consumer = create_test_file(temporary_directory(), "\n\n".join(declarations))
    result = run_test_subprocess(consumer)
    assert_eq(result["returncode"], 1)
    notes = result["tests"][0]["exception"]["notes"]
    assert_eq(len(notes), 1)
    assert_in("Fixture setup: " + names[0][:64] + "… (function)", notes[0])
    assert_eq(notes[0].split(" -> ")[-2:], ["…", f"{names[-1]} (function)"])
    assert_not_in(names[-2], notes[0])
    assert_lt(len(notes[0]), 400)

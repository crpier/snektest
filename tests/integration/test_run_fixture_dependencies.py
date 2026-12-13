"""Async run dependencies work before and after direct publication."""

lazy import json
lazy import os
lazy import subprocess
lazy import sys
lazy from textwrap import dedent

lazy from snektest import assert_eq, cases, temporary_directory
lazy from testutils.helpers import create_test_file


@cases(mark="slow")
def test_async_run_fixture_dependencies(
    backend: str, *, workers: bool, first: str
) -> None:
    directory = temporary_directory().resolve()
    consumer = create_test_file(
        directory,
        dedent(f"""\
            from collections.abc import AsyncGenerator
            from os import getpid
            from pathlib import Path

            from snektest import assert_eq, assert_is, assert_is_not, fixture, test

            type Descriptor = tuple[int, list[str]]
            originals: dict[str, Descriptor] = {{}}


            def record(event: str) -> None:
                with Path("lifecycle").open("a", encoding="utf-8") as ledger:
                    _ = ledger.write(event + "\\n")


            @fixture(scope="run")
            async def base() -> AsyncGenerator[Descriptor]:
                original = originals["base"] = (getpid(), ["ready"])
                record("base setup")
                try:
                    yield original
                finally:
                    assert_eq(original, (getpid(), ["ready"]))
                    record("base teardown")


            @fixture(scope="run")
            async def dependent() -> AsyncGenerator[Descriptor]:
                host_pid, values = await base()
                assert_eq((host_pid, values), (getpid(), ["ready"]))
                assert_is_not(values, originals["base"][1])
                original = originals["dependent"] = (host_pid, [*values, "dependent"])
                record("dependent setup")
                try:
                    yield original
                finally:
                    assert_eq(original, (getpid(), ["ready", "dependent"]))
                    record("dependent teardown")


            def check_copy(name: str, descriptor: Descriptor, expected: list[str]) -> None:
                host_pid, values = descriptor
                assert_eq(host_pid == getpid(), {not workers!r})
                assert_eq(values, expected)
                if name in originals:
                    assert_is_not(values, originals[name][1])


            @test(mutex="ordered")
            async def test_base() -> None:
                descriptor = await base()
                check_copy("base", descriptor, ["ready"])
                assert_is(await base(), descriptor)
                record("base body")


            @test(mutex="ordered")
            async def test_dependent() -> None:
                descriptor = await dependent()
                check_copy("dependent", descriptor, ["ready", "dependent"])
                assert_is(await dependent(), descriptor)
                descriptor[1].append("test-only mutation")
                record("dependent body")
            """),
    )
    second = "dependent" if first == "base" else "base"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "snektest",
            "--json-output",
            "--backend",
            backend,
            *(["--workers", "2"] if workers else []),
            f"{consumer}::test_{first}",
            f"{consumer}::test_{second}",
        ],
        cwd=directory,
        env={**os.environ, "XDG_CACHE_HOME": str(directory / "cache")},
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert_eq(result.returncode, 0, msg=result.stdout + result.stderr)
    report = json.loads(result.stdout)
    assert_eq([case["status"] for case in report["tests"]], ["passed", "passed"])
    assert_eq(report["run_teardown_failed"], 0)

    # Base first finishes a direct load before the dependent asks for it.
    middle = (
        ["base body", "dependent setup", "dependent body"]
        if first == "base"
        else ["dependent setup", "dependent body", "base body"]
    )
    assert_eq(
        (directory / "lifecycle").read_text(encoding="utf-8").splitlines(),
        ["base setup", *middle, "dependent teardown", "base teardown"],
    )


for backend in ("asyncio", "trio"):
    for workers in (False, True):
        for first in ("base", "dependent"):
            mode = "workers" if workers else "local"
            test_async_run_fixture_dependencies.case(
                f"{backend}-{mode}-{first}-first", backend, workers=workers, first=first
            )

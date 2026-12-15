"""A fired runner deadline stays actionable when user code swallows cancellation."""

lazy import json
lazy import subprocess
lazy import sys
lazy from collections.abc import AsyncGenerator
lazy from contextlib import aclosing
lazy from pathlib import Path
lazy from tempfile import TemporaryDirectory
lazy from textwrap import dedent

lazy import anyio

lazy from snektest import assert_eq, assert_in, assert_is_not_none, cases
lazy from snektest.fixtures import teardown_fixture

_PROBE = dedent("""\
    from collections.abc import AsyncGenerator
    from typing import Literal

    import anyio

    from snektest import assert_eq, cases, fixture, test

    type Outcome = Literal["swallow", "application-timeout", "independent-cancel"]

    async def drain(outcome: Outcome) -> None:
        if outcome == "independent-cancel":
            with anyio.CancelScope() as scope:
                scope.cancel()
                await anyio.sleep_forever()
            assert_eq(scope.cancelled_caught, True)
            print("application scope handled cancellation")
            return
        print("drain started")
        try:
            await anyio.sleep_forever()
        except anyio.get_cancelled_exc_class():
            print("drain interrupted")
            if outcome == "application-timeout":
                raise TimeoutError("application cleanup timed out") from None

    @cases
    async def test_body(outcome: Outcome) -> None:
        await drain(outcome)

    test_body.case("swallow", "swallow")
    test_body.case("independent-cancel", "independent-cancel")

    @fixture
    async def dependency() -> AsyncGenerator[int]:
        yield 7
        await anyio.sleep(0)
        print("dependency closed")

    @fixture
    async def resource(outcome: Outcome) -> AsyncGenerator[int]:
        value = await dependency()
        with anyio.CancelScope():
            yield value
            await drain(outcome)

    @cases
    async def test_teardown(outcome: Outcome) -> None:
        assert_eq(await resource(outcome), 7)

    test_teardown.case("swallow", "swallow")
    test_teardown.case("application-timeout", "application-timeout")
    test_teardown.case("independent-cancel", "independent-cancel")

    @test
    async def test_later() -> None:
        await anyio.sleep(0)
        print("later body ran")
    """)


@cases(mark="slow")
def test_fired_deadline_still_fails_after_normal_exit(
    backend: str, workers: tuple[str, ...]
) -> None:
    selectors = (
        "test_deadline.py::test_body[swallow]",
        "test_deadline.py::test_body[independent-cancel]",
        "test_deadline.py::test_teardown[swallow]",
        "test_deadline.py::test_teardown[application-timeout]",
        "test_deadline.py::test_teardown[independent-cancel]",
        "test_deadline.py::test_later",
    )
    with TemporaryDirectory() as temporary:
        directory = Path(temporary)
        _ = (directory / "test_deadline.py").write_text(_PROBE, encoding="utf-8")
        command = [
            sys.executable,
            "-m",
            "snektest",
            "--no-cache",
            "--backend",
            backend,
            "--timeout",
            "1.5" if workers else "0.25",
            *workers,
        ]
        completed = subprocess.run(
            [*command, "--json-output", *selectors],
            cwd=directory,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        console = subprocess.run(
            [*command, selectors[0], selectors[2]],
            cwd=directory,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )

    data = json.loads(completed.stdout)
    observed = completed.stdout + completed.stderr
    assert_eq(data["kind"], "test_run", msg=observed)
    assert_eq(data["schema_version"], 1)
    assert_eq(tuple(row["name"] for row in data["tests"]), selectors)
    body, body_cancel, teardown, application, teardown_cancel, later = data["tests"]
    assert_eq(body["captured_output"], "drain started\ndrain interrupted\n")
    assert_eq(
        teardown["fixture_teardown_output"],
        "drain started\ndrain interrupted\ndependency closed\n",
    )
    assert_eq(body["status"], "error")
    assert_eq(body["exception"]["type"], "TestTimeoutError")
    assert_eq(body_cancel["status"], "passed")
    assert_eq(
        body_cancel["captured_output"], "application scope handled cancellation\n"
    )
    assert_eq(teardown["status"], "passed")
    (failure,) = teardown["fixture_teardown_failures"]
    assert_eq(failure["fixture_name"], "resource")
    assert_eq(failure["exception"]["type"], "FixtureTeardownTimeoutError")
    assert_eq(application["status"], "passed")
    assert_eq(
        application["fixture_teardown_output"],
        "drain started\ndrain interrupted\ndependency closed\n",
    )
    (application_failure,) = application["fixture_teardown_failures"]
    assert_eq(application_failure["fixture_name"], "resource")
    assert_eq(application_failure["exception"]["type"], "TimeoutError")
    assert_eq(
        application_failure["exception"]["message"], "application cleanup timed out"
    )
    assert_eq(teardown_cancel["status"], "passed")
    assert_eq(teardown_cancel.get("fixture_teardown_failures", []), [])
    assert_eq(
        teardown_cancel["fixture_teardown_output"],
        "application scope handled cancellation\ndependency closed\n",
    )
    assert_eq(later["status"], "passed")
    assert_eq(later["captured_output"], "later body ran\n")
    assert_eq(
        (completed.returncode, data["errors"], data["fixture_teardown_failed"]),
        (1, 1, 2),
    )

    assert_eq(console.returncode, 1, msg=console.stdout + console.stderr)
    assert_in("TestTimeoutError", console.stdout)
    assert_in("FixtureTeardownTimeoutError", console.stdout)


test_fired_deadline_still_fails_after_normal_exit.case("asyncio-local", "asyncio", ())
test_fired_deadline_still_fails_after_normal_exit.case(
    "asyncio-worker", "asyncio", ("--workers", "1")
)
test_fired_deadline_still_fails_after_normal_exit.case("trio-local", "trio", ())
test_fired_deadline_still_fails_after_normal_exit.case(
    "trio-worker", "trio", ("--workers", "1")
)


@cases
async def test_raw_generator_teardown_classifies_its_deadline(
    *, application_error: bool
) -> None:
    events: list[str] = []

    async def resource() -> AsyncGenerator[int]:
        yield 7
        try:
            await anyio.sleep_forever()
        except anyio.get_cancelled_exc_class():
            events.append("drain interrupted")
            if application_error:
                msg = "raw application timeout"
                raise TimeoutError(msg) from None

    async with aclosing(resource()) as generator:
        assert_eq(await anext(generator), 7)
        failure = await teardown_fixture("resource", generator, cleanup_timeout=0.05)

    assert_eq(events, ["drain interrupted"])
    diagnostic = assert_is_not_none(failure)
    assert_eq(diagnostic.fixture_name, "resource")
    if application_error:
        assert_eq(diagnostic.exception.type_name, "TimeoutError")
        assert_eq(diagnostic.exception.message, "raw application timeout")
    else:
        assert_eq(diagnostic.exception.type_name, "FixtureTeardownTimeoutError")


test_raw_generator_teardown_classifies_its_deadline.case(
    "swallow", application_error=False
)
test_raw_generator_teardown_classifies_its_deadline.case(
    "application-timeout", application_error=True
)

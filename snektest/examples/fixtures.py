"""Fixture examples for snektest.

Concurrent async run loads share an in-flight request per identity. Workers drain
outstanding loads after waiter cancellation before returning a result or receiving
another command. Replacement workers restore published copies and cached failures
without repeating host setup. Cross-loads during batch release preserve existing
worker-local copies. Each descriptor restoration uses --timeout, unless
--no-timeout disables it; failed restoration aborts the run with an infrastructure
error. Broken decoder exception formatters retain safe publication diagnostics.

Run-fixture setup preserves interruption and cleans established dependencies.
Workers stop new dispatch, drain active work and tear down before propagating it.

Caller cancellation during cleanup waits for bounded teardown to finish, even
when repeated. Older fixtures and later scopes still receive teardown attempts.
Console progress flags a function teardown failure even after a passing body.
"""

lazy from collections.abc import AsyncGenerator, Generator

lazy from snektest import Scope, assert_eq, fixture, load_fixture, test


@fixture
def user_fixture() -> Generator[dict[str, str]]:
    """Create a fresh user for one test and tear it down afterward."""
    user: dict[str, str] = {"name": "Ada"}
    yield user
    user.clear()


@fixture(scope=Scope.SESSION)
async def config_fixture() -> AsyncGenerator[dict[str, str]]:
    """Create shared configuration once for the whole test session."""
    config: dict[str, str] = {"environment": "test"}
    yield config
    config.clear()


@fixture(scope=Scope.RUN)
def service_descriptor() -> Generator[tuple[str, int]]:
    """Publish inert connection details from one command-owned resource."""
    yield ("127.0.0.1", 5432)


@test(mark="fast")
def test_function_fixture() -> None:
    """Function fixtures are loaded first and torn down for each test."""
    user = load_fixture(user_fixture())

    assert_eq(user["name"], "Ada")


@test(mark="fast")
async def test_session_fixture() -> None:
    """Async session fixtures can be awaited at the start of async tests."""
    config = await load_fixture(config_fixture())

    assert_eq(config["environment"], "test")


@test(mark="fast", mutex="example-service")
def test_run_fixture() -> None:
    """Run descriptors are copied into the process executing this test."""
    host, port = load_fixture(service_descriptor())

    assert_eq((host, port), ("127.0.0.1", 5432))

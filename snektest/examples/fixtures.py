"""Call sync fixtures directly and await async fixtures.

Snektest owns setup and teardown; use a context manager for standalone setup.
A with statement around a fixture call enters the returned value, not the fixture.
Function fixtures can take arguments. Session and run fixtures take none;
run fixtures yield a pickleable descriptor rather than the live resource.
Keep decoding deterministic: a failed publication is cached for the run.

Only undelivered cases can be requeued; a started body is never retried.
With workers, keep shared cleanup in the run fixture: a dead worker cannot
tear down its session, but the separate host can still release the resource.

See `snektest --agent-docs fixtures` for lifetimes, dependencies, and cleanup.
"""

lazy from collections.abc import AsyncGenerator, Generator

lazy from snektest import Scope, assert_eq, fixture, test


@fixture
def user_fixture(name: str) -> Generator[dict[str, str]]:
    """Create a fresh user for one test and tear it down afterward."""
    user: dict[str, str] = {"name": name}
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
    user = user_fixture("Ada")

    assert_eq(user["name"], "Ada")


@test(mark="fast")
async def test_session_fixture() -> None:
    """Async session fixtures can be awaited at the start of async tests."""
    config = await config_fixture()

    assert_eq(config["environment"], "test")


@test(mark="fast", mutex="example-service")
def test_run_fixture() -> None:
    """Run descriptors are copied into the process executing this test."""
    host, port = service_descriptor()

    assert_eq((host, port), ("127.0.0.1", 5432))

"""Asyncio tests, async fixtures, and properties.

Await async helpers and fixtures. Use `ty check --error all` to catch bare
forgotten calls rather than relying on runtime warnings. Await tasks or use a
TaskGroup to retrieve their failures before the owning scope ends. See
`snektest --agent-docs async` for deadlines, offloads, and cleanup; use
`--example anyio` for either backend.

Use named strategies for keyword-only inputs. An enabled `@example` runs before
generated examples and shares the property selector; `@cases` gives rows their
own selectors. Assert and return None. See `snektest --agent-docs properties`
for example phases and controls across awaits.
"""

lazy import asyncio
lazy from collections.abc import AsyncGenerator

lazy from hypothesis import Phase, event, example, note, settings, target
lazy from hypothesis import strategies as st

lazy from snektest import (
    assert_eq,
    assert_false,
    assert_raises_group,
    fixture,
    temporary_directory,
    test,
    test_hypothesis,
)


async def fetch_username() -> str:
    """Pretend to call an async application boundary."""
    await asyncio.sleep(0)
    return "ada"


@test(mark="fast")
async def test_async_code() -> None:
    """Direct awaits can appear in the traceback if a body deadline fires.

    Local --pdb prefers a frame in this test file when cancellation provides one.
    """
    username = await fetch_username()
    assert_eq(username.upper(), "ADA")


def blocking_uppercase(value: str) -> str:
    """Represent a blocking application call that cannot run on the event loop."""
    return value.upper()


@test(mark="medium")
async def test_blocking_application_call() -> None:
    """Offload blocking work; an outer supervisor must bound its thread."""
    result = await asyncio.to_thread(blocking_uppercase, "snek")
    assert_eq(result, "SNEK")


@test(mark="medium")
async def test_missing_settings() -> None:
    """Check a TaskGroup failure and inspect the original typed exception."""
    missing = temporary_directory() / "settings.toml"
    # A failing task can cancel its siblings before they raise.
    with assert_raises_group(FileNotFoundError) as caught:
        async with asyncio.TaskGroup() as tasks:
            _ = tasks.create_task(
                asyncio.to_thread(missing.read_text, encoding="utf-8")
            )

    (error,) = caught.exceptions
    assert_eq(error.filename, str(missing))


async def serve_until_cancelled() -> None:
    """Represent background work owned by a fixture."""
    _ = await asyncio.Event().wait()


@fixture
async def background_server() -> AsyncGenerator[asyncio.Task[None]]:
    """Keep background work alive until fixture teardown."""
    # TaskGroup waits for cancellation and propagates unexpected failures.
    async with asyncio.TaskGroup() as tasks:
        server_task = tasks.create_task(serve_until_cancelled())
        try:
            # Protect setup before yielding as well as normal fixture teardown.
            await asyncio.sleep(0)
            yield server_task
        finally:
            if not server_task.done():
                _ = server_task.cancel()


@test(mark="fast")
async def test_fixture_owned_background_task() -> None:
    """Fixture-owned tasks are not classified as test leaks."""
    server_task = await background_server()
    await asyncio.sleep(0)
    assert_false(server_task.done())


@settings(max_examples=1, phases=[Phase.generate], database=None, deadline=None)
@test_hypothesis(st.just("ada"), st.data(), mark="fast")
async def test_async_property(username: str, data: st.DataObject) -> None:
    """Controls work after awaits without leaking into unrelated loop tasks."""
    await asyncio.sleep(0)
    suffix = data.draw(st.just("!"), label="suffix")
    event("async example")
    target(float(len(username)))
    # The console shows this note after the assertion, alongside named inputs.
    note(f"username: {username}")
    assert_eq(username.upper() + suffix, "ADA!")


@settings(max_examples=20, derandomize=True)
@test_hypothesis(
    suffix=st.text(min_size=1, max_size=5), raw=st.text(max_size=20), mark="fast"
)
@example(raw="keep me", suffix="")  # The generated suffix is never empty.
async def test_remove_suffix(raw: str, *, suffix: str) -> None:
    await asyncio.sleep(0)
    assert (raw + suffix).removesuffix(suffix) == raw  # noqa: S101 -- demonstrate a test statement

"""Asyncio tests, async fixtures, and properties.

Save as test_async.py. To see the revision check before the delivery wait:
    snektest --collect-only test_async.py
    snektest test_async.py::test_publish_delivers_to_next_revision

Await async helpers and fixtures. Use `ty check --error all` to catch bare
forgotten calls rather than relying on runtime warnings. Await tasks or use a
TaskGroup to retrieve their failures before the owning scope ends. Await the
future from shield or gather too. Clean up in finally and propagate cancellation:
returning normally after a Snektest deadline fires still counts as a timeout.
Raising CancelledError yourself fails the case; it doesn't cancel the runner.
In fixture teardown, an escaping CancelledError, skip() or xfail() reports a
teardown failure. Handle expected child cancellation when joining a task.
Test bodies can share a task. Scope ContextVar changes with `with var.set(value):`
inside the test, not across a synchronous fixture's yield.
See `snektest --agent-docs async` for deadlines, offloads, and cleanup; use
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


class RevisionFeed:
    """Publish to the next revision's mailbox and return the assigned revision."""

    def __init__(self, revision: int) -> None:
        self._revision = revision
        self._mailboxes: dict[int, asyncio.Queue[str]] = {}

    def updates_for(self, revision: int) -> asyncio.Queue[str]:
        if revision not in self._mailboxes:
            self._mailboxes[revision] = asyncio.Queue()
        return self._mailboxes[revision]

    async def publish(self, message: str) -> int:
        self._revision += 1
        await self.updates_for(self._revision).put(message)
        return self._revision


@test(mark="fast")
async def test_publish_delivers_to_next_revision() -> None:
    feed = RevisionFeed(revision=7)
    updates = feed.updates_for(8)

    revision = await feed.publish("draft approved")

    # A wrong revision can send the update to a different mailbox.
    assert_eq(revision, 8)
    delivered = await asyncio.wait_for(updates.get(), timeout=1)
    assert_eq(delivered, "draft approved")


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


async def serve_uppercase(
    requests: asyncio.Queue[str], replies: asyncio.Queue[str], ready: asyncio.Event
) -> None:
    ready.set()
    while True:
        request = await requests.get()
        replies.put_nowait(request.upper())


@fixture
async def background_server() -> AsyncGenerator[
    tuple[asyncio.Queue[str], asyncio.Queue[str]]
]:
    """Keep background work alive until fixture teardown."""
    requests = asyncio.Queue[str]()
    replies = asyncio.Queue[str]()
    ready = asyncio.Event()
    # TaskGroup waits for cancellation and propagates unexpected failures.
    async with asyncio.TaskGroup() as tasks:
        server_task = tasks.create_task(serve_uppercase(requests, replies, ready))
        try:
            # Protect setup before yielding as well as normal fixture teardown.
            _ = await asyncio.wait_for(ready.wait(), timeout=1)
            yield requests, replies
        finally:
            _ = server_task.cancel()


@test(mark="fast")
async def test_fixture_owned_background_task() -> None:
    """Exercise the fixture-owned service; readiness is not a reply."""
    requests, replies = await background_server()
    requests.put_nowait("ada")
    assert_eq(await asyncio.wait_for(replies.get(), timeout=1), "ADA")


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

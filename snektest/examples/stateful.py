"""Generate orders for pending work and in-flight asyncio deliveries.

Save as test_stateful.py. Collect with `snektest --collect-only test_stateful.py`,
then run `snektest test_stateful.py` on asyncio (the default backend).
See `snektest --agent-docs stateful` for when pending values are enough.
"""

lazy import asyncio
lazy from collections.abc import Awaitable, Callable
lazy from typing import Literal

lazy from hypothesis import settings
lazy from hypothesis import strategies as st

lazy from snektest import test, test_hypothesis


class _Document:
    def __init__(self) -> None:
        self._revision = 1
        self._renders: dict[int, str] = {}
        self._published: int | None = None

    @property
    def preview(self) -> str | None:
        revision = self._published
        return None if revision is None else self._renders.get(revision)

    def render(self, text: str) -> int:
        self._renders[self._revision] = text
        return self._revision  # The pending publication carries this revision.

    def cleanup(self) -> None:
        for revision in tuple(self._renders):
            if revision < self._revision:
                del self._renders[revision]

    def replace(self) -> None:
        self._revision += 1
        self._published = None

    def publish(self, revision: int) -> None:
        if revision == self._revision:
            self._published = revision


type _Action = Literal["cleanup", "replace", "publish original"]
_ACTIONS: tuple[_Action, ...] = ("cleanup", "replace", "publish original")


@settings(max_examples=20, derandomize=True, deadline=None)
@test_hypothesis(st.permutations(_ACTIONS))
def test_publication_order(order: list[_Action]) -> None:
    document = _Document()
    original, replacement = "first preview", "revised preview"
    pending = document.render(original)
    assert document.preview is None  # noqa: S101 -- demonstrate a test statement

    # Each action can be attempted once in any order, even a stale publication.
    replaced = False
    expected: str | None = None
    for action in order:
        match action:
            case "cleanup":
                document.cleanup()
            case "replace":
                document.replace()
                replaced, expected = True, None
            case "publish original":
                document.publish(pending)
                if not replaced:
                    expected = original
        assert document.preview == expected  # noqa: S101 -- demonstrate a test statement

    pending = document.render(replacement)
    assert document.preview is None  # noqa: S101 -- demonstrate a test statement
    document.publish(pending)
    assert document.preview == replacement  # noqa: S101 -- demonstrate a test statement


class _Replica:
    def __init__(self) -> None:
        self.version = 0

    async def receive(self, transport: Callable[[], Awaitable[int]]) -> None:
        version = await transport()
        if version > self.version:  # noqa: PLR1730 -- keep the stale-delivery guard explicit
            self.version = version


async def _park_delivery(
    tasks: asyncio.TaskGroup, replica: _Replica, version: int
) -> tuple[asyncio.Event, asyncio.Task[None]]:
    ready, release = asyncio.Event(), asyncio.Event()

    async def transport() -> int:
        ready.set()
        await release.wait()
        return version

    delivery = tasks.create_task(replica.receive(transport))
    await ready.wait()
    return release, delivery


@settings(max_examples=20, derandomize=True, deadline=None)
@test_hypothesis(st.data())
async def test_replica_converges(data: st.DataObject) -> None:
    count = data.draw(st.integers(min_value=2, max_value=4), label="version count")
    replica = _Replica()  # Fresh even when Hypothesis shrinks a failure.
    delivered: list[int] = []

    # The group cancels and joins deliveries still parked if a check fails.
    async with asyncio.TaskGroup() as tasks:
        pending = {
            version: await _park_delivery(tasks, replica, version)
            for version in range(1, count + 1)
        }
        initial_version = 0
        assert replica.version == initial_version  # noqa: S101 -- demonstrate a test statement
        for step in range(1, count + 1):
            # The next legal actions are exactly the still-pending versions.
            version = data.draw(
                st.sampled_from(tuple(pending)), label=f"delivery {step}"
            )
            release, delivery = pending.pop(version)
            release.set()
            await delivery  # Opening the gate is not proof the replica updated.
            delivered.append(version)
            assert replica.version == max(delivered)  # noqa: S101 -- demonstrate a test statement


@test
async def test_stale_delivery() -> None:
    replica = _Replica()
    old_version, new_version = 1, 2
    async with asyncio.TaskGroup() as tasks:
        release_old, old = await _park_delivery(tasks, replica, old_version)
        release_new, new = await _park_delivery(tasks, replica, new_version)

        release_new.set()
        await new
        assert replica.version == new_version  # noqa: S101 -- demonstrate a test statement

        release_old.set()
        await old
        assert replica.version == new_version  # noqa: S101 -- demonstrate a test statement

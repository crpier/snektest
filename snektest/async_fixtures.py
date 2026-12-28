"""Keep an async generator's entire fixture lifetime in its owning task."""

lazy import warnings
lazy from collections.abc import AsyncGenerator, Callable, Coroutine
lazy from contextlib import suppress
lazy from dataclasses import dataclass
lazy from inspect import AGEN_SUSPENDED, getasyncgenstate
lazy from sys import exc_info
lazy from types import TracebackType

lazy import trio

lazy from snektest.models import (
    DEFAULT_CLEANUP_TIMEOUT_SECONDS,
    BadRequestError,
    FixtureError,
    FixtureTeardownTimeoutError,
    RunInfrastructureError,
)
lazy from snektest.output import fixture_warning_capture, relay_fixture_warnings
lazy from snektest.runtime import cancelled_errors, current_backend
lazy from snektest.runtime import timeout as runtime_timeout
lazy from snektest.runtime_tasks import (
    ResultCell,
    Task,
    TrioTask,
    event,
    shield,
    spawn,
    wait,
)
lazy from snektest.task_cleanup import task_scope


@dataclass(frozen=True)
class _Value[T]:
    value: T


@dataclass(frozen=True)
class _Failure:
    error: BaseException
    traceback: TracebackType | None


class AsyncFixtureDriver[T]:
    """Deliver setup while keeping task-local scopes alive until teardown.

    Exceptions cross the setup seam as values so SystemExit/KeyboardInterrupt
    cannot terminate the event loop inside the fixture's child task.
    """

    def __init__(
        self,
        name: str,
        generator: AsyncGenerator[T],
        setup: Callable[[], Coroutine[object, object, T]],
    ) -> None:
        self.name = name
        self.generator = generator
        self._ready = ResultCell[_Value[T] | _Failure]()
        self._warnings: list[warnings.WarningMessage] = []
        self._release = event()
        self._timeout = DEFAULT_CLEANUP_TIMEOUT_SECONDS
        self._yielded = False
        self._setup_observed = False
        self._cleanup_cancelled = False
        self.waiter_cancelled = False
        with task_scope(generator):
            self.task = spawn(
                self._run(setup), name=f"snektest fixture {name}", eager_start=False
            )
        self.task.add_done_callback(self._consume_error)

    def _consume_error(self, task: Task[BaseException | None]) -> None:
        if not self._ready.done():
            _ = self._ready.cancel()
        if not task.cancelled():
            _ = task.exception()

    async def _run(
        self, setup: Callable[[], Coroutine[object, object, T]]
    ) -> BaseException | None:
        with fixture_warning_capture() as self._warnings:
            return await self._lifetime(setup)

    async def _lifetime(
        self, setup: Callable[[], Coroutine[object, object, T]]
    ) -> BaseException | None:
        try:
            value = await setup()
        except BaseException as error:
            if isinstance(error, (*cancelled_errors(), GeneratorExit)):
                _ = self._ready.cancel()
            else:
                self._ready.set_result(_Failure(error, exc_info()[2]))
            if isinstance(error, GeneratorExit):
                raise
            if getasyncgenstate(self.generator) != AGEN_SUSPENDED:
                if isinstance(error, (SystemExit, KeyboardInterrupt)):
                    return error
                raise
            # Descriptor validation can fail after the generator yielded. It
            # still needs teardown in this task even though setup was rejected.
        else:
            self._ready.set_result(_Value(value))
        self._yielded = True
        try:
            try:
                await self._release.wait()
            except cancelled_errors() as error:
                # A fixture's own task group/scope can interrupt its suspended
                # yield. Unwind it in this same task, not at loop shutdown.
                with suppress(StopAsyncIteration):
                    _ = await self.generator.athrow(error)
                msg = f"Async fixture {self.name} stopped before teardown"
                raise FixtureError(msg) from error
            await self._advance()
        except (SystemExit, KeyboardInterrupt, *cancelled_errors()) as error:
            # asyncio.shield loses the original cancellation message and frames
            # if the task itself ends cancelled. Return the teardown fault intact.
            return error
        return None

    async def _advance(self) -> None:
        if isinstance(self.task, TrioTask):
            # The task's OUTER scope owns this deadline. Inserting a new scope
            # beneath a generator's suspended user scope corrupts Trio's LIFO.
            try:
                await self._advance_generator()
            except trio.Cancelled as error:
                if error.source != "deadline" or not self._trio_teardown_expired():
                    raise
                raise FixtureTeardownTimeoutError(self.name, self._timeout) from None
            if self._trio_teardown_expired():
                raise FixtureTeardownTimeoutError(self.name, self._timeout)
            return
        limit = runtime_timeout(self._timeout)
        application_timeout = False
        try:
            async with limit:
                try:
                    await self._advance_generator()
                except TimeoutError:
                    application_timeout = True
                    raise
        except TimeoutError:
            if application_timeout or not limit.expired():
                raise
            raise FixtureTeardownTimeoutError(self.name, self._timeout) from None
        if limit.expired():
            raise FixtureTeardownTimeoutError(self.name, self._timeout)

    def _trio_teardown_expired(self) -> bool:
        # Trio's active cancel_called property can itself fire an overdue
        # deadline. First require a cancellation the runtime has already fired.
        return (
            isinstance(self.task, TrioTask)
            and bool(self.task.cancelling())
            and self.task.deadline_expired()
        )

    async def _advance_generator(self) -> None:
        try:
            _ = await anext(self.generator)
        except StopAsyncIteration:
            return
        msg = f"Incorrect fixture function {self.name} yielded more than once"
        error = BadRequestError(msg)
        try:
            with suppress(StopAsyncIteration):
                _ = await self.generator.athrow(error)
        finally:
            with suppress(GeneratorExit):
                await self.generator.aclose()
        raise error

    async def wait_setup(self, *, cancel_with_waiter: bool = False) -> T:
        try:
            outcome = await shield(self._ready)
        except cancelled_errors():
            if self._ready.cancelled():
                self._setup_observed = True
            if (
                cancel_with_waiter
                and not self._cleanup_cancelled
                and not self._ready.done()
            ):
                self.waiter_cancelled = True
                _ = self.task.cancel()
            raise
        finally:
            self.flush_warnings()
        self._setup_observed = True
        if isinstance(outcome, _Failure):
            # Snapshots follow the setup task, not previous waiters' re-raises.
            _fixture_setup_origin = outcome.traceback
            raise outcome.error
        return outcome.value

    def flush_warnings(self) -> None:
        relay_fixture_warnings(self._warnings)

    def cancel_setup(self) -> None:
        """Let registry cleanup account for this unfinished setup exactly once."""
        self._cleanup_cancelled = True
        if not self.waiter_cancelled:
            _ = self.task.cancel()

    async def teardown(self, cleanup_timeout: float) -> None:
        if not self._yielded and (
            self._setup_observed or self._cleanup_cancelled or self.task.cancelled()
        ):
            return
        self._timeout = cleanup_timeout
        if isinstance(self.task, TrioTask) and not self.task.done():
            self.task.set_deadline(cleanup_timeout)
        self._release.set()
        try:
            if current_backend() == "trio":
                _, pending = await wait({self.task}, timeout_seconds=cleanup_timeout)
                if pending:
                    # The task's earlier deadline already requests cancellation.
                    # Let it finish unwinding without cancelling it again or
                    # replacing the real outcome with the waiter's timeout.
                    _, pending = await wait(pending, timeout_seconds=cleanup_timeout)
                    if pending:
                        msg = (
                            f"Trio fixture {self.name} did not stop within "
                            f"{cleanup_timeout:g}s of its teardown deadline; refusing "
                            "to continue the run. Native shutdown may require an "
                            "outer process deadline."
                        )
                        raise RunInfrastructureError(msg)
            error = await shield(self.task)
            if error is not None:
                raise error
        finally:
            self.flush_warnings()

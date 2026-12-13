"""Native task supervision without moving Trio coroutines across task identities.

Asyncio retains owned native tasks until completion and, for unretrieved
exceptions, until the owner's cleanup boundary.
Trio-managed tasks own a cancel scope and carry an explicit context copy.
An instrument inventories native descendants as well, but never cancels their
nursery (which may own host work).
"""

lazy import asyncio
lazy from collections.abc import Awaitable, Callable, Coroutine, Generator, Iterable
lazy from contextlib import contextmanager
lazy from contextvars import Context, ContextVar, copy_context
lazy from types import GetSetDescriptorType, TracebackType
lazy from typing import Any, NoReturn, cast, override

lazy import trio

lazy from snektest.diagnostics import append_diagnostic_notes, snapshot_exception
lazy from snektest.models import ExceptionDiagnostic, RunInfrastructureError
lazy from snektest.runtime import current_backend, timeout
lazy from snektest.task_cleanup import cleanup_budget, task_owner
lazy from snektest.task_diagnostics import MAX_TASK_NOTES, asyncio_task_name


async def _cancellation() -> BaseException:
    with trio.CancelScope() as scope:
        scope.cancel()
        try:
            await trio.lowlevel.checkpoint()
        except trio.Cancelled as error:
            return error
    msg = "Cancelled checkpoint returned without cancellation"
    raise RuntimeError(msg)


async def cancellation_error() -> BaseException:
    if current_backend() == "asyncio":
        return asyncio.CancelledError()
    return await _cancellation()


async def raise_cancelled(message: str) -> NoReturn:
    if current_backend() == "asyncio":
        raise asyncio.CancelledError(message)
    raise await _cancellation()


class ResultCell[T]:
    """A one-shot value; shielded waiters cannot cancel shared fixture setup."""

    def __init__(self) -> None:
        self._asyncio: asyncio.Future[T] | None = None
        self._event: trio.Event | None = None
        self._value: T | None = None
        self._error: BaseException | None = None
        self._cancelled = False
        if current_backend() == "asyncio":
            self._asyncio = asyncio.get_running_loop().create_future()
        else:
            self._event = trio.Event()

    def done(self) -> bool:
        if self._asyncio is not None:
            return self._asyncio.done()
        return self._event is not None and self._event.is_set()

    def cancelled(self) -> bool:
        return (
            self._asyncio.cancelled() if self._asyncio is not None else self._cancelled
        )

    def cancel(self) -> bool:
        if self._asyncio is not None:
            return self._asyncio.cancel()
        if self.done():
            return False
        self._cancelled = True
        if self._event is not None:
            self._event.set()
        return True

    def set_result(self, value: T) -> None:
        if self._asyncio is not None:
            self._asyncio.set_result(value)
            return
        if self.done():
            raise asyncio.InvalidStateError
        self._value = value
        if self._event is not None:
            self._event.set()

    def set_exception(self, error: BaseException) -> None:
        if self._asyncio is not None:
            self._asyncio.set_exception(error)
            return
        if self.done():
            raise asyncio.InvalidStateError
        self._error = error
        if self._event is not None:
            self._event.set()

    def result(self) -> T:
        if self._asyncio is not None:
            return self._asyncio.result()
        if not self.done() or self._cancelled:
            raise asyncio.InvalidStateError
        if self._error is not None:
            raise self._error
        return cast("T", self._value)

    async def wait(self) -> T:
        if self._asyncio is not None:
            return await asyncio.shield(self._asyncio)
        if self._event is not None:
            await self._event.wait()
        if self._cancelled:
            raise await _cancellation()
        return self.result()


class TrioTask[T]:
    def __init__(self, native: trio.lowlevel.Task, *, managed: bool = False) -> None:
        self.native = native
        self._managed = managed
        self._scope: trio.CancelScope | None = None
        self._cancel_requested = False
        self._done = False
        self._error: BaseException | None = None
        self._value: T | None = None
        self._callbacks: list[Callable[[Task[T]], object]] = []
        self._finished = trio.Event()

    def get_context(self) -> Context:
        return self.native.context

    def done(self) -> bool:
        return self._done

    def cancelled(self) -> bool:
        return isinstance(self._error, trio.Cancelled)

    def cancelling(self) -> int:
        if self.native is trio.lowlevel.current_task():
            return int(trio.current_effective_deadline() == float("-inf"))
        return int(self._cancel_requested)

    def set_deadline(self, seconds: float) -> None:
        if self._scope is None:
            msg = "Managed task deadline set before task entry"
            raise RuntimeError(msg)
        self._scope.deadline = trio.current_time() + seconds

    def deadline_expired(self) -> bool:
        return (
            self._scope is not None
            and self._scope.cancel_called
            and not self._cancel_requested
            and trio.current_time() >= self._scope.deadline
        )

    def cancel(self) -> bool:
        if self.done() or not self._managed:
            return False
        self._cancel_requested = True
        if self._scope is not None:
            self._scope.cancel()
        return True

    def result(self) -> T:
        if not self.done():
            raise asyncio.InvalidStateError
        if self._error is not None:
            raise self._error
        return cast("T", self._value)

    def exception(self) -> BaseException | None:
        if not self.done():
            raise asyncio.InvalidStateError
        if self.cancelled() and self._error is not None:
            raise self._error
        return self._error

    def add_done_callback(self, callback: Callable[[Task[T]], object]) -> None:
        if self.done():
            _ = callback(self)
        else:
            self._callbacks.append(callback)

    def remove_done_callback(self, callback: Callable[[Task[T]], object]) -> int:
        before = len(self._callbacks)
        self._callbacks = [item for item in self._callbacks if item is not callback]
        return before - len(self._callbacks)

    def finish(self) -> None:
        self._done = True
        self._finished.set()
        callbacks, self._callbacks = self._callbacks, []
        for callback in callbacks:
            try:
                _ = callback(self)
            except BaseException as error:
                # A system-task exception must never escape into Trio's kernel.
                self._error = (
                    error
                    if self._error is None
                    else BaseExceptionGroup(
                        "Task and completion callback failed", [self._error, error]
                    )
                )

    async def wait(self) -> T:
        await self._finished.wait()
        return self.result()

    async def execute(self, coroutine: Coroutine[Any, Any, T]) -> None:
        try:
            with trio.CancelScope() as self._scope:
                if self._cancel_requested:
                    coroutine.close()
                    self._error = await _cancellation()
                else:
                    try:
                        self._value = await coroutine
                    except BaseException as error:
                        self._error = error
        except BaseException as error:
            self._error = error
        finally:
            self.finish()


type Task[T] = asyncio.Task[T] | TrioTask[T]


type _AsyncioFactory = Callable[..., asyncio.Future[Any]]


def _unretrieved(task: asyncio.Task[Any]) -> bool:
    # Use CPython's native descriptor, not a possibly shadowing subclass
    # attribute. Other Future implementations do not provide this signal.
    descriptor = vars(asyncio.Future).get("_log_traceback")
    if not isinstance(descriptor, GetSetDescriptorType):
        return False
    try:
        return descriptor.__get__(task, type(task)) is True
    except AttributeError, TypeError:
        return False


class _AsyncioOwner:
    def __init__(self, identity: object) -> None:
        # Keep the identity alive while its id is an active registry key.
        self.identity = identity
        self.tasks: dict[int, asyncio.Task[Any]] = {}
        self.retired = False
        self._prunes = 0

    def prune(self, task: asyncio.Task[Any]) -> None:
        if self.retired:
            return
        if not _unretrieved(task):
            self.tasks.pop(id(task), None)
        # A failed task can be retrieved well after its done callbacks. Sweep
        # occasionally, charging the scan to completions since the last scan.
        self._prunes += 1
        if self._prunes >= max(32, len(self.tasks)):
            self._prunes = 0
            self.tasks = {
                key: item
                for key, item in self.tasks.items()
                if not asyncio.Task.done(item) or _unretrieved(item)
            }

    def retire(self) -> None:
        self.retired = True
        self.tasks.clear()


_asyncio_registry: ContextVar[_AsyncioTasks | None] = ContextVar(
    "snektest_asyncio_task_registry", default=None
)


def register_asyncio_owner(identity: object) -> None:
    registry = _asyncio_registry.get()
    if registry is not None and registry.scopes:
        registry.register(identity)


class _AsyncioTasks:
    def __init__(self, previous: _AsyncioFactory | None) -> None:
        self.previous = previous
        self.scopes = 0
        self.owners: dict[int, _AsyncioOwner] = {}
        # Releasing a reference needs neither fixture nor embedding context.
        self._callback_context = Context()

    def register(self, identity: object) -> None:
        key = id(identity)
        if key not in self.owners:
            self.owners[key] = _AsyncioOwner(identity)

    def __call__(
        self,
        loop: asyncio.AbstractEventLoop,
        coroutine: Coroutine[Any, Any, Any],
        /,
        **kwargs: Any,
    ) -> asyncio.Future[Any]:
        if self.previous is None:
            task = asyncio.Task(coroutine, loop=loop, **kwargs)
        else:
            task = self.previous(loop, coroutine, **kwargs)
        # Inspect the task's effective context, not the creator's. The caller
        # or its factory can supply a different context, and eager tasks can
        # already be done. asyncio.all_tasks() alone only holds weak refs.
        if not self.scopes or not issubclass(type(task), asyncio.Task):
            return task
        task = cast("asyncio.Task[Any]", task)
        identity = task_owner(asyncio.Task.get_context(task))
        # A copied context can outlive its owner. Only task_scope registers
        # identities; a stale task context cannot resurrect an owner.
        owner = self.owners.get(id(identity)) if identity is not None else None
        if owner is None:
            return task
        if asyncio.Task.done(task) and not _unretrieved(task):
            return task
        owner.tasks[id(task)] = task

        def completed(done: asyncio.Task[Any]) -> None:
            if owner.retired:
                return
            if _unretrieved(done):
                # Let already-queued user callbacks retrieve the exception first.
                _ = loop.call_soon(owner.prune, done, context=self._callback_context)
            else:
                owner.prune(done)

        asyncio.Task.add_done_callback(task, completed, context=self._callback_context)
        return task


def asyncio_completion_candidates(identity: object) -> tuple[asyncio.Task[Any], ...]:
    registry = _asyncio_registry.get()
    owner = registry.owners.get(id(identity)) if registry is not None else None
    if owner is None:
        return ()
    return tuple(task for task in owner.tasks.values() if _unretrieved(task))


def retire_asyncio_owner(identity: object) -> None:
    registry = _asyncio_registry.get()
    if registry is not None and (owner := registry.owners.pop(id(identity), None)):
        owner.retire()


def snapshot_unretrieved_tasks(
    candidates: tuple[asyncio.Task[Any], ...],
) -> tuple[ExceptionDiagnostic, ...]:
    diagnostics: list[ExceptionDiagnostic] = []
    omitted = 0
    for task in candidates:
        if not _unretrieved(task):
            continue
        error = asyncio.Task.exception(task)
        if error is None:
            continue
        if len(diagnostics) == MAX_TASK_NOTES:
            omitted += 1
            continue
        name = asyncio_task_name(task)
        traceback = cast(
            "TracebackType | None",
            BaseException.__dict__["__traceback__"].__get__(error),
        )
        diagnostic = snapshot_exception(type(error), error, traceback)
        diagnostics.append(
            append_diagnostic_notes(
                diagnostic, (f"Unretrieved exception in asyncio task {name}",)
            )
        )
    if omitted:
        diagnostics[-1] = append_diagnostic_notes(
            diagnostics[-1],
            (f"Additional unretrieved task exceptions omitted ({omitted})",),
        )
    return tuple(diagnostics)


@contextmanager
def _asyncio_task_registry() -> Generator[None]:
    loop = asyncio.get_running_loop()
    previous = loop.get_task_factory()
    # Nested scopes on this loop share retention instead of wrapping twice.
    if isinstance(previous, _AsyncioTasks) and previous.scopes:
        registry = previous
    else:
        registry = _AsyncioTasks(previous)
        loop.set_task_factory(registry)
    registry.scopes += 1
    token = _asyncio_registry.set(registry)
    try:
        yield
    finally:
        _asyncio_registry.reset(token)
        registry.scopes -= 1
        if not registry.scopes:
            try:
                # Do not undo a factory replacement made by the host.
                if loop.get_task_factory() is registry:
                    loop.set_task_factory(registry.previous)
            finally:
                for owner in registry.owners.values():
                    owner.retire()
                registry.owners.clear()


class _TrioTasks:
    def __init__(self) -> None:
        self.tasks: dict[trio.lowlevel.Task, TrioTask[Any]] = {}


def _instrument(state: _TrioTasks) -> trio.abc.Instrument:
    class Census(trio.abc.Instrument):
        @override
        def task_spawned(self, task: trio.lowlevel.Task) -> None:
            state.tasks[task] = TrioTask(task)

        @override
        def task_exited(self, task: trio.lowlevel.Task) -> None:
            handle = state.tasks.pop(task, None)
            if handle is not None:
                handle.finish()

    return Census()


_trio_tasks: ContextVar[_TrioTasks | None] = ContextVar(
    "snektest_trio_tasks", default=None
)


@contextmanager
def task_registry() -> Generator[None]:
    if current_backend() == "asyncio":
        with _asyncio_task_registry():
            yield
        return
    if _trio_tasks.get() is not None:
        yield
        return
    state = _TrioTasks()
    task = trio.lowlevel.current_task()
    state.tasks[task] = TrioTask(task)
    instrument = _instrument(state)
    trio.lowlevel.add_instrument(instrument)
    token = _trio_tasks.set(state)
    try:
        yield
    finally:
        trio.lowlevel.remove_instrument(instrument)
        _trio_tasks.reset(token)


def spawn[T](
    coroutine: Coroutine[Any, Any, T],
    *,
    name: str | None = None,
    eager_start: bool | None = None,
) -> Task[T]:
    if current_backend() == "asyncio":
        return asyncio.create_task(coroutine, name=name, eager_start=eager_start)
    state = _trio_tasks.get()
    if state is None:
        coroutine.close()
        msg = "Trio task supervision requires a runtime scope"
        raise RuntimeError(msg)
    handle: TrioTask[T] | None = None

    async def execute() -> None:
        if handle is not None:
            await handle.execute(coroutine)

    try:
        native = trio.lowlevel.spawn_system_task(
            execute, name=name, context=copy_context()
        )
    except BaseException:
        coroutine.close()
        raise
    handle = TrioTask(native, managed=True)
    state.tasks[native] = handle
    return handle


def event() -> asyncio.Event | trio.Event:
    return asyncio.Event() if current_backend() == "asyncio" else trio.Event()


def current_task() -> Task[Any] | None:
    if current_backend() == "asyncio":
        return asyncio.current_task()
    state = _trio_tasks.get()
    return state.tasks.get(trio.lowlevel.current_task()) if state is not None else None


def all_tasks() -> set[Task[Any]]:
    if current_backend() == "asyncio":
        return set(asyncio.all_tasks())
    state = _trio_tasks.get()
    return set(state.tasks.values()) if state is not None else set()


async def shield[T](pending: Task[T] | ResultCell[T]) -> T:
    if isinstance(pending, TrioTask):
        return await cast("TrioTask[T]", pending).wait()
    if isinstance(pending, ResultCell):
        return await cast("ResultCell[T]", pending).wait()
    return await asyncio.shield(pending)


@contextmanager
def cancellation_shield(*, enabled: bool = True) -> Generator[None]:
    if current_backend() == "trio" and enabled:
        with trio.CancelScope(shield=True):
            yield
    else:
        yield


async def wait(
    tasks: Iterable[Task[Any]],
    *,
    timeout_seconds: float | None = None,
    first_completed: bool = False,
) -> tuple[set[Task[Any]], set[Task[Any]]]:
    pending = set(tasks)
    if not pending:
        return set(), set()
    if current_backend() == "asyncio":
        native = {task for task in pending if isinstance(task, asyncio.Task)}
        completed, unfinished = await asyncio.wait(
            native,
            timeout=timeout_seconds,
            return_when=asyncio.FIRST_COMPLETED
            if first_completed
            else asyncio.ALL_COMPLETED,
        )
        return set(completed), set(unfinished)
    return await _wait_trio(
        pending, timeout_seconds=timeout_seconds, first_completed=first_completed
    )


async def gather[T](
    *awaitables: Awaitable[T], return_exceptions: bool = False
) -> list[T | BaseException]:
    if current_backend() == "asyncio":
        return list(
            await asyncio.gather(*awaitables, return_exceptions=return_exceptions)
        )

    async def capture(awaitable: Awaitable[T]) -> tuple[bool, T | BaseException]:
        try:
            return True, await awaitable
        except BaseException as error:
            return False, error

    tasks = [spawn(capture(awaitable)) for awaitable in awaitables]
    try:
        outcomes = [await shield(task) for task in tasks]
        values: list[T | BaseException] = []
        for success, outcome in outcomes:
            if (
                not success
                and not return_exceptions
                and isinstance(outcome, BaseException)
            ):
                raise outcome
            values.append(outcome)
        return values
    finally:
        unfinished = {task for task in tasks if not task.done()}
        if unfinished:
            for task in unfinished:
                _ = task.cancel()
            with cancellation_shield():
                _, remaining = await wait(
                    unfinished, timeout_seconds=cleanup_budget.get()
                )
                if remaining:
                    msg = "Trio concurrent operations resisted cleanup; refusing to continue the run"
                    raise RunInfrastructureError(msg)


async def _wait_trio(
    pending: set[Task[Any]],
    *,
    timeout_seconds: float | None,
    first_completed: bool,
) -> tuple[set[Task[Any]], set[Task[Any]]]:
    changed = trio.Event()

    def wake(_: Task[Any]) -> None:
        changed.set()

    for task in pending:
        task.add_done_callback(wake)
    limit = timeout(timeout_seconds)
    try:
        async with limit:
            # A zero-time wait still gives runnable children one scheduling turn.
            if timeout_seconds == 0:
                await trio.lowlevel.cancel_shielded_checkpoint()
            while pending and not all(task.done() for task in pending):
                if first_completed and any(task.done() for task in pending):
                    break
                await changed.wait()
                changed = trio.Event()
    except TimeoutError:
        if not limit.expired():
            raise
    finally:
        for task in pending:
            _ = task.remove_done_callback(wake)
    return (
        {task for task in pending if task.done()},
        {task for task in pending if not task.done()},
    )

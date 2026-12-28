"""Task ownership and bounded cleanup shared by tests and fixtures."""

lazy import asyncio
lazy from collections.abc import Callable, Coroutine, Generator
lazy from contextlib import contextmanager
lazy from contextvars import Context, ContextVar
lazy from dataclasses import dataclass, replace
lazy from functools import wraps
lazy from typing import Any

lazy from snektest.diagnostics import snapshot_exception
lazy from snektest.models import (
    DEFAULT_CLEANUP_TIMEOUT_SECONDS,
    ExceptionDiagnostic,
    RunInfrastructureError,
)
lazy from snektest.runtime import cancelled_errors, current_backend, current_time
lazy from snektest.runtime_tasks import (
    Task,
    all_tasks,
    asyncio_completion_candidates,
    cancellation_shield,
    current_task,
    register_asyncio_owner,
    retire_asyncio_owner,
    shield,
    snapshot_unretrieved_tasks,
    spawn,
)
lazy from snektest.runtime_tasks import (
    wait as wait_tasks,
)
lazy from snektest.task_diagnostics import MAX_TASK_NOTES, asyncio_task_note

_task_owner: ContextVar[object | None] = ContextVar("snektest_task_owner", default=None)
"""The innermost test or fixture owns newly created tasks, not its caller."""


def task_owner(context: Context) -> object | None:
    """Return the owner in a native task's effective context."""
    return context.get(_task_owner)


@contextmanager
def task_scope(owner: object) -> Generator[None]:
    """Attribute child tasks to one lifetime, restoring the parent on exit.

    Descendants inherit ownership through their task context. Fixture setup and
    teardown use the same identity even if setup raises before yielding.
    """
    register_asyncio_owner(owner)
    token = _task_owner.set(owner)
    try:
        yield
    finally:
        _task_owner.reset(token)


cleanup_budget: ContextVar[float] = ContextVar(
    "snektest_cleanup_budget", default=DEFAULT_CLEANUP_TIMEOUT_SECONDS
)
"""Run cleanup ceiling inherited by async property examples."""
cleanup_failures: ContextVar[list[ExceptionDiagnostic] | None] = ContextVar(
    "snektest_cleanup_failures", default=None
)
"""Attributed cleanup errors discovered inside a test-body adapter."""


@contextmanager
def collect_cleanup(timeout: float | None) -> Generator[list[ExceptionDiagnostic]]:
    """Carry the run budget and retain adapter cleanup diagnostics for its test."""
    failures: list[ExceptionDiagnostic] = []
    budget_token = cleanup_budget.set(
        DEFAULT_CLEANUP_TIMEOUT_SECONDS if timeout is None else timeout
    )
    failures_token = cleanup_failures.set(failures)
    try:
        yield failures
    finally:
        cleanup_failures.reset(failures_token)
        cleanup_budget.reset(budget_token)


@dataclass(frozen=True)
class _CleanupValue[T]:
    value: T


def defer_cancellation[**P, T](
    cleanup: Callable[P, Coroutine[Any, Any, T]],
) -> Callable[P, Coroutine[Any, Any, T]]:
    """Finish a bounded cleanup phase before propagating caller cancellation.

    Keep a strong task reference and wait through repeated cancellation requests.
    Cleanup itself remains responsible for its deadlines. Capture BaseException
    inside the child so interruption cannot terminate the event loop prematurely.
    """

    @wraps(cleanup)
    async def wrapped(*args: P.args, **kwargs: P.kwargs) -> T:
        async def capture() -> _CleanupValue[T] | BaseException:
            try:
                return _CleanupValue(await cleanup(*args, **kwargs))
            except BaseException as error:
                return error

        pending = spawn(capture(), name="snektest cleanup")
        interruption: BaseException | None = None
        while not pending.done():
            try:
                with cancellation_shield(enabled=interruption is not None):
                    _ = await shield(pending)
            except cancelled_errors() as error:
                if interruption is None:
                    interruption = error
        outcome = pending.result()
        if interruption is not None:
            raise interruption
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome.value

    return wrapped


@dataclass(frozen=True)
class TaskCleanup:
    """Counts and immutable diagnostics from one bounded cancellation attempt."""

    resistant: int
    total: int
    failures: tuple[ExceptionDiagnostic, ...] = ()
    notes: tuple[str, ...] = ()
    unretrieved: tuple[ExceptionDiagnostic, ...] = ()


def _capture_task_notes(notes: list[str], tasks: set[Task[Any]]) -> None:
    for task in tasks:
        if len(notes) == MAX_TASK_NOTES:
            break
        if (note := asyncio_task_note(task)) is not None:
            notes.append(note)


def _force_close_tasks(tasks: set[Task[Any]]) -> list[ExceptionDiagnostic]:
    """Contain synchronous finalizer errors and always wake the closed task."""
    failures: list[ExceptionDiagnostic] = []
    for task in tasks:
        if not isinstance(task, asyncio.Task):
            msg = "Only asyncio tasks support forced coroutine closure"
            raise RunInfrastructureError(msg)
        coroutine = task.get_coro()
        if coroutine is not None:
            try:
                task.get_context().run(coroutine.close)
            except BaseException as error:
                failures.append(
                    snapshot_exception(type(error), error, error.__traceback__)
                )
        _ = task.cancel()
    return failures


async def cancel_tasks(  # noqa: C901
    tasks: set[Task[Any]],
    *,
    timeout: float,  # noqa: ASYNC109
    discover: Callable[[], set[Task[Any]]] | None = None,
    already_cancelled: bool = False,
) -> TaskCleanup:
    """Reap owned generations under one deadline, then force-close survivors.

    Re-scan after each cancellation wave. At the deadline, close newly spawned
    coroutines before giving them a chance to start another generation. A run
    cannot safely continue if tasks still survive that final bounded attempt.
    Synchronous finalizers remain subject to the outer process timeout.
    """
    deadline = current_time() + timeout
    pending = {task for task in tasks if not task.done()}
    total = 0
    resistant_count = 0
    failures: list[ExceptionDiagnostic] = []
    notes: list[str] = []
    while pending:
        total += len(pending)
        _capture_task_notes(notes, pending)
        remaining = deadline - current_time()
        if remaining > 0:
            # A second cancel can interrupt a cooperative async finalizer.
            for task in () if already_cancelled else pending:
                _ = task.cancel()
            already_cancelled = False
            completed, pending = await wait_tasks(pending, timeout_seconds=remaining)
            for task in completed:
                if not task.cancelled():
                    _ = task.exception()
        if pending:
            if current_backend() == "trio":
                msg = (
                    f"Trio cleanup could not stop {len(pending)} owned tasks "
                    f"within {timeout:g}s; refusing to continue the run. "
                    "Native shutdown may require an outer process deadline."
                )
                raise RunInfrastructureError(msg)
            resistant_count += len(pending)
            failures.extend(_force_close_tasks(pending))
            newcomers = discover() - pending if discover is not None else set()
            total += len(newcomers)
            _capture_task_notes(notes, newcomers)
            failures.extend(_force_close_tasks(newcomers))
            completed, survivors = await wait_tasks(
                pending | newcomers, timeout_seconds=0
            )
            for task in completed:
                if not task.cancelled():
                    _ = task.exception()
            if discover is not None:
                survivors |= discover()
            if survivors:
                msg = (
                    f"Task cleanup could not stop {len(survivors)} owned tasks "
                    f"within {timeout:g}s; refusing to continue the run."
                )
                raise RunInfrastructureError(msg)
            break
        pending = discover() if discover is not None else set()
    if len(notes) == MAX_TASK_NOTES and total > len(notes):
        notes.append(f"Additional leaked task details omitted ({total - len(notes)})")
    return TaskCleanup(
        resistant=resistant_count,
        total=total,
        failures=tuple(failures),
        notes=tuple(notes),
    )


@defer_cancellation
async def cancel_owned_tasks(
    owner: object,
    *,
    timeout: float,  # noqa: ASYNC109
) -> TaskCleanup:
    """Reap one owner's descendants without touching nested or unrelated owners.

    Discovery and cancellation share a deadline, including cancellation-created
    descendants. Repeated caller cancellation waits for this cleanup to finish.
    """

    def owned_tasks() -> set[Task[Any]]:
        caller = current_task()
        return {
            task
            for task in all_tasks()
            if task is not caller
            and not task.done()
            and task_owner(task.get_context()) is owner
        }

    try:
        cleanup = await cancel_tasks(
            owned_tasks(), timeout=timeout, discover=owned_tasks
        )
        candidates = asyncio_completion_candidates(owner)
    finally:
        retire_asyncio_owner(owner)
    if not candidates:
        return cleanup
    # The census is fixed at retirement. Put a marker behind callbacks already
    # queued by those completions, without granting more tasks a grace period.
    loop = asyncio.get_running_loop()
    callbacks_ran = loop.create_future()
    _ = loop.call_soon(callbacks_ran.set_result, None, context=Context())
    await callbacks_ran
    return replace(cleanup, unretrieved=snapshot_unretrieved_tasks(candidates))

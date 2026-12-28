"""Fixture registry: per-run ownership of caching, setup, and teardown."""

lazy import sys
lazy from collections.abc import (
    AsyncGenerator,
    AsyncIterator,
    Callable,
    Generator,
    Iterable,
)
lazy from contextlib import contextmanager
lazy from contextvars import ContextVar
lazy from dataclasses import dataclass, field
lazy from inspect import isasyncgen, isfunction, isgenerator
lazy from os import PathLike
lazy from pathlib import Path
lazy from pickle import HIGHEST_PROTOCOL, dumps, loads
lazy from types import TracebackType
lazy from typing import Any, Literal, cast

lazy from snektest._call_shape import call_shape
lazy from snektest._run_fixture_failure import RunFixtureFailure
lazy from snektest.annotations import AsyncFixture, Coroutine, Fixture, Scope
lazy from snektest.async_fixtures import AsyncFixtureDriver
lazy from snektest.diagnostics import FixtureSetupStep, snapshot_exception
lazy from snektest.models import (
    DEFAULT_CLEANUP_TIMEOUT_SECONDS,
    BadRequestError,
    FixtureError,
    FixtureTaskLeakError,
    FixtureTeardownTimeoutError,
    RunInfrastructureError,
    TeardownFailure,
    UnreachableError,
    _OutcomeSignal,
    _SkipSignal,
)
lazy from snektest.progress import activity
lazy from snektest.runtime import cancelled_errors, host_cancelled_errors
lazy from snektest.runtime import timeout as runtime_timeout
lazy from snektest.task_cleanup import (
    cancel_owned_tasks,
    cancel_tasks,
    defer_cancellation,
    task_scope,
)
lazy from snektest.temporary import TemporaryDirectories

type _FixtureGenerator = AsyncFixtureDriver[Any] | AsyncGenerator[Any] | Generator[Any]
type _PendingSetups = dict[AsyncFixtureDriver[Any], _PendingAsyncFixtureSetup[Any]]
type _Dependents = dict[_FixtureGenerator, list[_FixtureGenerator]]
type _SessionSlot = tuple[_FixtureGenerator, object, str]
type _RunFixtureHandle = Fixture[Any] | AsyncFixture[Any]
type _RunFixtureLoader = Callable[[_RunFixtureHandle], object]

_MAX_RUN_DESCRIPTOR_BYTES = 1024 * 1024
"""Largest serialized descriptor published by a run fixture."""


def ensure_session_fixture_has_no_parameters(function: object, name: str) -> None:
    """Protect session fixture caching from call-argument-dependent values."""
    parameters = call_shape(cast("Callable[..., object]", function)).parameters
    if not parameters:
        return

    parameter_names = ", ".join(parameters)
    qualname = cast("str", getattr(function, "__qualname__", name))
    msg = (
        f"Session fixture {qualname} cannot accept parameters: {parameter_names}. "
        "Session fixtures are cached once per fixture function; use a function fixture for parameter-dependent setup, or return a factory/cache from a zero-argument session fixture."
    )
    raise FixtureError(msg)


def _first_sync_value[T](
    _fixture_setup_step: FixtureSetupStep, generator: Generator[T]
) -> T:
    try:
        return next(generator)
    except StopIteration:
        msg = f"Fixture {_fixture_setup_step.name} did not yield a value"
        raise FixtureError(msg) from None


async def _first_async_value[T](
    _fixture_setup_step: FixtureSetupStep, generator: AsyncGenerator[T]
) -> T:
    try:
        return await anext(generator)
    except StopAsyncIteration:
        msg = f"Fixture {_fixture_setup_step.name} did not yield a value"
        raise FixtureError(msg) from None


@dataclass(eq=False, slots=True)
class _PendingAsyncFixtureSetup[T]:
    """One async setup's identity and active dependency waits."""

    driver: AsyncFixtureDriver[T]
    # Copied contexts share the attempt. None means it can no longer own waits.
    waits: dict[_PendingAsyncFixtureSetup[Any], int] | None = field(
        default_factory=dict
    )

    @property
    def name(self) -> str:
        return self.driver.name


type _SetupFrame = tuple[
    object, FixtureSetupStep, _PendingAsyncFixtureSetup[Any] | None
]


def _run_fixture_site(generator: _FixtureGenerator) -> tuple[str, int, str] | None:
    """Use the suspended yield if serialization failed without a user frame."""
    if isinstance(generator, AsyncFixtureDriver):
        generator = generator.generator
    if isasyncgen(generator):
        frame, code = generator.ag_frame, generator.ag_code
    elif isgenerator(generator):
        frame, code = generator.gi_frame, generator.gi_code
    else:
        return None
    line = frame.f_lineno if frame is not None else None
    if not isinstance(line, int):
        line = code.co_firstlineno
    return code.co_filename, line, code.co_name


@dataclass(frozen=True)
class _RunFixtureInterruption:
    """Carry setup interruption through a child task without stopping its loop."""

    interruption: BaseException


async def _teardown_async_fixture(
    fixture_name: str,
    generator: AsyncIterator[Any],
    cleanup_timeout: float,
) -> None:
    """Advance async teardown and distinguish its own timeout from user errors."""
    cancel_scope = runtime_timeout(cleanup_timeout)
    application_timeout = False
    try:
        async with cancel_scope:
            try:
                await anext(generator)
            except TimeoutError:
                application_timeout = True
                raise
    except StopAsyncIteration, TimeoutError:
        # StopAsyncIteration is the generator's successful teardown result.
        if not application_timeout and cancel_scope.expired():
            raise FixtureTeardownTimeoutError(fixture_name, cleanup_timeout) from None
        raise


async def teardown_fixture(
    fixture_name: str,
    generator: object,
    *,
    cleanup_timeout: float = DEFAULT_CLEANUP_TIMEOUT_SECONDS,
    scope: str | None = None,
    exc_info_provider: Callable[
        [], tuple[object | None, object | None, TracebackType | None]
    ] = sys.exc_info,
) -> TeardownFailure | None:
    """Advance one fixture (sync or async) through teardown, capturing failure."""
    try:
        with (
            task_scope(generator),
            activity("fixture_teardown", fixture=fixture_name, scope=scope),
        ):
            if isinstance(generator, AsyncFixtureDriver):
                await generator.teardown(cleanup_timeout)
                return None
            if isasyncgen(generator):
                await _teardown_async_fixture(fixture_name, generator, cleanup_timeout)
            elif isgenerator(generator):
                next(generator)
                generator.close()
        msg = f"Incorrect fixture function {fixture_name} yielded more than once"
        raise BadRequestError(msg)  # noqa: TRY301
    except StopAsyncIteration, StopIteration:
        return None
    except RunInfrastructureError:
        raise
    except _OutcomeSignal as signal:
        action = "skip" if isinstance(signal, _SkipSignal) else "xfail"
        msg = f"Cannot {action} during fixture teardown: {signal.reason}"
        return TeardownFailure(
            exception=snapshot_exception(
                FixtureError, FixtureError(msg), signal.__traceback__
            ),
            fixture_name=fixture_name,
        )
    except Exception, BadRequestError:
        exc_type, exc_value, traceback = exc_info_provider()
        if exc_type is None or exc_value is None or traceback is None:
            msg = "Invalid exception info gathered during teardown. This shouldn't be possible!"
            raise UnreachableError(msg) from None
        return TeardownFailure(
            exception=snapshot_exception(
                cast("type[BaseException]", exc_type),
                cast("BaseException", exc_value),
                traceback,
            ),
            fixture_name=fixture_name,
        )


async def _cleanup_fixture_tasks(
    fixture_name: str,
    owner: object,
    *,
    cleanup_timeout: float,
) -> list[TeardownFailure]:
    """Attribute abandoned work and unretrieved task errors to their fixture."""

    identity = owner.generator if isinstance(owner, AsyncFixtureDriver) else owner
    try:
        cleanup = await cancel_owned_tasks(identity, timeout=cleanup_timeout)
    finally:
        if isinstance(owner, AsyncFixtureDriver):
            owner.flush_warnings()
    unretrieved = [
        TeardownFailure(exception=diagnostic, fixture_name=fixture_name)
        for diagnostic in cleanup.unretrieved
    ]
    if not cleanup.total:
        return unretrieved

    try:
        failure = FixtureTaskLeakError(fixture_name, cleanup.total)
        for note in cleanup.notes:
            failure.add_note(note)
        raise failure
    except FixtureTaskLeakError as error:
        traceback = error.__traceback__
        if traceback is None:
            msg = "Fixture task leak had no traceback. This shouldn't be possible!"
            raise UnreachableError(msg) from None
        return [
            TeardownFailure(
                exception=snapshot_exception(type(error), error, traceback),
                fixture_name=fixture_name,
            ),
            *(
                TeardownFailure(exception=diagnostic, fixture_name=fixture_name)
                for diagnostic in cleanup.failures
            ),
            *unretrieved,
        ]


async def _teardown_fixture_attempt(
    name: str,
    generator: _FixtureGenerator,
    failures: list[TeardownFailure],
    *,
    cleanup_timeout: float,
    scope: str,
) -> None:
    """Record generator teardown before reaping that attempt's descendants."""
    try:
        failure = await teardown_fixture(
            name, generator, cleanup_timeout=cleanup_timeout, scope=scope
        )
    except host_cancelled_errors() as error:
        # Registry teardown runs in defer_cancellation's private cleanup task.
        # Caller cancellation waits outside it; this came from the fixture.
        failure = TeardownFailure(
            exception=snapshot_exception(type(error), error, error.__traceback__),
            fixture_name=name,
        )
    if failure is not None:
        failures.append(failure)
    failures.extend(
        await _cleanup_fixture_tasks(name, generator, cleanup_timeout=cleanup_timeout)
    )


def _pending_dependents(pending: _PendingSetups) -> _Dependents:
    """Freeze active waits before cancellation destroys the dependency graph."""
    dependents: _Dependents = {}
    for driver, attempt in pending.items():
        for dependency in attempt.waits or ():
            if dependency.driver in pending:  # same scope
                dependents.setdefault(dependency.driver, []).append(driver)
    return dependents


def _teardown_order(
    stack: list[tuple[str, _FixtureGenerator]], dependents: _Dependents
) -> Iterable[tuple[str, _FixtureGenerator]]:
    """Keep LIFO except when cancellation registered a dependent too early."""
    if not dependents:
        yield from reversed(stack)
        return
    names = {generator: name for name, generator in stack}
    # Active waits are acyclic. Visit dependents first, once per attempt,
    # without a recursion limit or assuming all drivers reached setup.
    remaining = list(names)
    while remaining:
        generator = remaining[-1]
        if (children := dependents.pop(generator, None)) is not None:
            remaining.extend(children)
        else:
            remaining.pop()
            if (name := names.pop(generator, None)) is not None:
                yield name, generator


async def _cancel_pending_setups(
    pending: _PendingSetups,
    *,
    cleanup_timeout: float,
    abandoned: bool = False,
) -> tuple[list[TeardownFailure], _Dependents]:
    """Bound unfinished setup before tearing down its established dependencies.

    Cancelling all setups first releases shared dependency waits. Cooperative
    cancellation is normal shutdown for cached fixtures. Function setup left
    pending when its test returns is abandoned work. Resistant setup and cleanup
    errors are fixture teardown failures. Descendants are reaped with their fixture
    after its setup has unwound and registered its teardown attempt.
    """
    dependents = _pending_dependents(pending)
    setups = [driver for driver in pending if not driver.task.done()]
    for driver in setups:
        driver.cancel_setup()
    failures: list[TeardownFailure] = []
    for driver in setups:
        task = driver.task
        name = driver.name
        cleanup = await cancel_tasks(
            {task}, timeout=cleanup_timeout, already_cancelled=True
        )
        cleanup_error: BaseException | None = None
        if cleanup.resistant:
            cleanup_error = FixtureTeardownTimeoutError(name, cleanup_timeout)
        elif not task.cancelled():
            cleanup_error = task.exception()
            if cleanup_error is None:
                outcome: object = task.result()
                if isinstance(outcome, BaseException):
                    cleanup_error = outcome
        if cleanup_error is None and abandoned and not driver.waiter_cancelled:
            cleanup_error = FixtureTaskLeakError(name, 1)
        if cleanup_error is not None:
            try:
                raise cleanup_error  # noqa: TRY301
            except BaseException as error:
                failures.append(
                    TeardownFailure(
                        exception=snapshot_exception(
                            type(error), error, error.__traceback__
                        ),
                        fixture_name=name,
                    )
                )
        failures.extend(
            TeardownFailure(exception=diagnostic, fixture_name=name)
            for diagnostic in cleanup.failures
        )
    return failures, dependents


class FixtureRegistry:
    """Owns all fixture state and teardown for a single test run.

    A fresh registry is created per run and reached ambiently through a
    `ContextVar`. It caches session fixtures (keyed by the decorated function),
    tracks active function fixtures for first-in-last-out teardown, and drives
    the concurrent-first-await machinery for async session fixtures.
    """

    def __init__(self) -> None:
        self.temporary_directories = TemporaryDirectories()
        self._pending_function_tasks: _PendingSetups = {}
        self._cancelled_dependents: _Dependents = {}
        self._session: dict[object, _SessionSlot] = {}
        # Cache entries can be retried; every attempted generator retains cleanup.
        self._session_stack: list[tuple[str, _FixtureGenerator]] = []
        self._pending_session_tasks: _PendingSetups = {}
        self._run: dict[object, _SessionSlot] = {}
        self._run_copies: dict[object, object] = {}
        self._run_order: list[object] = []
        self._pending_run_tasks: _PendingSetups = {}
        self._function_stack: list[tuple[str, _FixtureGenerator]] = []
        self._loading_session: ContextVar[str | None] = ContextVar(
            f"snektest_loading_session_{id(self)}", default=None
        )
        self._loading_run: ContextVar[str | None] = ContextVar(
            f"snektest_loading_run_{id(self)}", default=None
        )
        self._setup_stack: ContextVar[tuple[_SetupFrame, ...]] = ContextVar(
            f"snektest_fixture_setup_stack_{id(self)}", default=()
        )
        self._tearing_down = False
        self._function_teardown_started = False
        self._test_lifetime: object | None = None
        self._session_closed = False
        self._run_closed = False

    def start_test(self) -> None:
        """Open a fresh function lifetime before executing the next test."""
        self._function_teardown_started = False
        self._test_lifetime = object()
        _current_test_lifetime.set(self._test_lifetime)
        self.temporary_directories.start_test()

    def fixture_call_lifetime(
        self, name: str, *, called_in: object | None = None
    ) -> object | None:
        """Require a live test or cached setup; return the caller's test token."""
        self._ensure_loading_allowed()
        if called_in is not None and (
            called_in is not self._test_lifetime or self._function_teardown_started
        ):
            msg = f"Fixture {name} must be awaited in the test lifetime that called it"
            raise FixtureError(msg)
        if self._loading_run.get() is not None and not self._run_closed:
            return None
        if self._loading_session.get() is not None and not self._session_closed:
            return None
        lifetime = _current_test_lifetime.get()
        if lifetime is None or lifetime is not self._test_lifetime:
            raise _inactive_fixture_error(name)
        if self._function_teardown_started:
            msg = "Fixtures cannot be loaded after fixture teardown has started"
            raise FixtureError(msg)
        return lifetime

    def _ensure_function_loading_allowed(self) -> None:
        self._ensure_loading_allowed()
        if self._function_teardown_started:
            msg = "Fixtures cannot be loaded after fixture teardown has started"
            raise FixtureError(msg)

    def allocate_temporary_directory(
        self,
        *,
        base: str | PathLike[str] | None,
        retention: Literal["never", "on-failure", "always"],
    ) -> Path:
        self.fixture_call_lifetime("temporary_directory")
        if self._loading_run.get() is not None:
            msg = "temporary_directory supports test/function and session lifetimes, not run fixtures"
            raise FixtureError(msg)
        return self.temporary_directories.allocate(
            base, retention, session=self._loading_session.get() is not None
        )

    def _ensure_loading_allowed(self) -> None:
        if self._tearing_down:
            msg = "Fixtures cannot be loaded after fixture teardown has started"
            raise FixtureError(msg)

    def ensure_dependency_scope(self, scope: Scope, name: str) -> None:
        """Reject acquisition of a shorter-lived dependency before it starts."""
        loading_run = self._loading_run.get()
        if scope is Scope.SESSION and loading_run is not None:
            msg = (
                f"Run fixture {loading_run} cannot depend on session fixture "
                f"{name}; the run fixture outlives each worker session."
            )
            # Read only if this traceback reaches a diagnostic snapshot.
            _fixture_setup_step = FixtureSetupStep(name, scope)
            raise FixtureError(msg)
        loading_parent = loading_run or self._loading_session.get()
        if scope is Scope.FUNCTION and loading_parent is not None:
            msg = (
                f"Cached fixture {loading_parent} cannot depend on function "
                f"fixture {name}. Function fixtures are torn down after each "
                "test, before their longer-lived dependents."
            )
            _fixture_setup_step = FixtureSetupStep(name, scope)
            raise FixtureError(msg)

    def _reject_dependency_cycle(self, key: object, name: str) -> None:
        stack = self._setup_stack.get()
        if not any(active_key is key for active_key, _, _ in stack):
            return
        cycle_start = next(
            index for index, (active_key, _, _) in enumerate(stack) if active_key is key
        )
        cycle_names = [step.name for _, step, _ in stack[cycle_start:]]
        cycle = " -> ".join([*cycle_names, name])
        msg = f"Fixture dependency cycle detected: {cycle}"
        raise FixtureError(msg)

    @staticmethod
    def _reject_wait_cycle(
        source: _PendingAsyncFixtureSetup[Any], target: _PendingAsyncFixtureSetup[Any]
    ) -> None:
        """Find a path back to the caller before adding a new wait edge."""
        if source is not target and not bool(target.waits):
            return
        parents: dict[
            _PendingAsyncFixtureSetup[Any], _PendingAsyncFixtureSetup[Any] | None
        ] = {target: None}
        frontier = [target]
        while frontier:
            attempt = frontier.pop()
            if attempt is source:
                names = [target.name]
                while attempt is not None:
                    names.append(attempt.name)
                    attempt = parents[attempt]
                cycle = " -> ".join(reversed(names))
                msg = f"Fixture dependency cycle detected: {cycle}"
                raise FixtureError(msg)
            for dependency in attempt.waits or ():
                if dependency not in parents:
                    parents[dependency] = attempt
                    frontier.append(dependency)

    async def _wait_setup[T](
        self, pending: _PendingAsyncFixtureSetup[T], *, cancel_with_waiter: bool = False
    ) -> T:
        stack = self._setup_stack.get()
        source = stack[-1][2] if stack else None
        if source is None or (waits := source.waits) is None or pending.waits is None:
            return await pending.driver.wait_setup(
                cancel_with_waiter=cancel_with_waiter
            )
        # The inherited stack is not a wait path: setup runs in independent
        # tasks, and any one waiter for a shared setup can be cancelled.
        count = waits.get(pending, 0)
        if not count:
            self._reject_wait_cycle(source, pending)
        waits[pending] = count + 1
        try:
            return await pending.driver.wait_setup(
                cancel_with_waiter=cancel_with_waiter
            )
        except cancelled_errors():
            # A cancelled function waiter can unwind before scope shutdown,
            # taking the live wait edge with it. Function calls are unique;
            # cached waiters, by contrast, may detach and reverse direction.
            if cancel_with_waiter and not self._tearing_down:
                self._cancelled_dependents[pending.driver] = [source.driver]
            raise
        finally:
            if (remaining := waits[pending] - 1) != 0:
                waits[pending] = remaining
            else:
                del waits[pending]

    @contextmanager
    def _fixture_setup_scope(
        self,
        key: object,
        name: str,
        scope: Scope,
        *,
        attempt: _PendingAsyncFixtureSetup[Any] | None = None,
    ) -> Generator[FixtureSetupStep]:
        """Track setup dependencies and reject cycles before recursing."""
        stack = self._setup_stack.get()
        if attempt is None or scope is Scope.FUNCTION:
            self._reject_dependency_cycle(key, name)
        step = FixtureSetupStep(name, scope)
        token = self._setup_stack.set((*stack, (key, step, attempt)))
        try:
            with activity(
                "fixture_setup",
                fixture=name,
                scope=scope,
                file=key.__code__.co_filename if isfunction(key) else None,
            ):
                yield step
        finally:
            if attempt is not None:
                attempt.waits = None
            self._setup_stack.reset(token)

    @contextmanager
    def _session_setup_scope(self, name: str) -> Generator[None]:
        """Mark that a session fixture is mid-setup, to forbid function deps."""
        token = self._loading_session.set(name)
        try:
            yield
        finally:
            self._loading_session.reset(token)

    @contextmanager
    def _run_setup_scope(self, name: str) -> Generator[None]:
        """Mark run setup so shorter-lived dependencies can be rejected."""
        token = self._loading_run.set(name)
        try:
            yield
        finally:
            self._loading_run.reset(token)

    def load_function[R](
        self, handle: Fixture[R] | AsyncFixture[R]
    ) -> R | Coroutine[R]:
        """Set up a function-scoped fixture and register it for teardown.

        A fixture may depend on another by calling it in its body.
        The dependency is registered for teardown after its own setup attempt
        finishes, so it lands below the depending fixture on the teardown stack
        and is torn down *after* it (the depending fixture may use the dependency
        during teardown). A session fixture may not depend on a function fixture:
        the function fixture is torn down after each test while the session
        fixture outlives it, so the dependency is rejected here.
        """
        self._ensure_function_loading_allowed()
        self._reject_dependency_cycle(handle.key, handle.name)
        self.ensure_dependency_scope(Scope.FUNCTION, handle.name)
        if isinstance(handle, AsyncFixture):
            agen = handle.make()
            return cast(
                "Coroutine[R]",
                self._setup_async_function(handle.key, handle.name, agen),
            )
        gen = handle.make()
        with (
            self._fixture_setup_scope(handle.key, handle.name, Scope.FUNCTION) as step,
            task_scope(gen),
        ):
            try:
                value = _first_sync_value(step, gen)
            finally:
                self._function_stack.append((handle.name, gen))
        return value

    async def _setup_async_function[R](
        self, key: object, name: str, agen: AsyncGenerator[R]
    ) -> R:
        """Retain unfinished setup and keep its generator in one owning task."""

        self._ensure_function_loading_allowed()

        async def setup() -> R:
            with self._fixture_setup_scope(
                key, name, Scope.FUNCTION, attempt=pending
            ) as step:
                try:
                    return await _first_async_value(step, agen)
                finally:
                    self._function_stack.append((name, driver))
                    _ = self._pending_function_tasks.pop(driver, None)

        driver = AsyncFixtureDriver(name, agen, setup)
        pending = _PendingAsyncFixtureSetup(driver)
        self._pending_function_tasks[driver] = pending
        driver.task.add_done_callback(
            lambda _: self._pending_function_tasks.pop(driver, None)
        )
        return await self._wait_setup(pending, cancel_with_waiter=True)

    def load_session[R](self, handle: Fixture[R] | AsyncFixture[R]) -> R | Coroutine[R]:
        """Set up a session-scoped fixture once and reuse it thereafter."""
        self._ensure_loading_allowed()
        if not isinstance(handle, AsyncFixture):
            self._reject_dependency_cycle(handle.key, handle.name)
        self.ensure_dependency_scope(Scope.SESSION, handle.name)
        if isinstance(handle, AsyncFixture):
            return self._load_session_async(cast("AsyncFixture[R]", handle))
        return self._load_session_sync(handle)

    def load_run[R](self, handle: Fixture[R] | AsyncFixture[R]) -> R | Coroutine[R]:
        """Load a local worker copy of one host-owned run descriptor."""
        self._ensure_loading_allowed()
        if not isinstance(handle, AsyncFixture):
            self._reject_dependency_cycle(handle.key, handle.name)
        if handle.key in self._run_copies:
            cached_copy = cast("R", self._run_copies[handle.key])
            if isinstance(handle, AsyncFixture):
                return self._wrap_async_result(cached_copy)
            return cached_copy
        payload = self.load_run_payload(handle)
        if isinstance(handle, AsyncFixture):

            async def decode() -> R:
                serialized = await cast("Coroutine[bytes]", payload)
                return self._decode_run_copy(handle, serialized)

            return cast("Coroutine[R]", decode())
        return self._decode_run_copy(handle, cast("bytes", payload))

    def _decode_run_copy[R](
        self, handle: Fixture[R] | AsyncFixture[R], payload: bytes
    ) -> R:
        # Another waiter may already have published or rejected these bytes.
        if handle.key in self._run_copies:
            return cast("R", self._run_copies[handle.key])
        if (failure := self.run_setup_failure(handle)) is not None:
            raise failure.to_error() from None
        try:
            descriptor = cast("R", loads(payload))  # noqa: S301
        except (GeneratorExit, SystemExit, KeyboardInterrupt, *cancelled_errors()):
            raise
        except BaseException as exc:
            failure = RunFixtureFailure.capture(handle.name, exc)
            # Setup already registered teardown. Replace only its payload.
            generator, _, name = self._run[handle.key]
            self._run[handle.key] = (generator, failure, name)
        else:
            self._run_copies[handle.key] = descriptor
            return descriptor
        raise failure.to_error() from None

    def load_run_payload(self, handle: _RunFixtureHandle) -> bytes | Coroutine[bytes]:
        """Return validated descriptor bytes, through a coroutine for async fixtures."""
        self._ensure_loading_allowed()
        if not isinstance(handle, AsyncFixture):
            self._reject_dependency_cycle(handle.key, handle.name)
        slot = self._run.get(handle.key)
        if slot is not None:
            cached = slot[1]
            if isinstance(cached, _RunFixtureInterruption):
                raise cached.interruption
            if isinstance(cached, RunFixtureFailure):
                raise cached.to_error() from None
            if isinstance(cached, _PendingAsyncFixtureSetup):
                return cast("Coroutine[bytes]", self._wait_setup(cached))
            payload = cast("bytes", cached)
            if isinstance(handle, AsyncFixture):
                return self._wrap_async_result(payload)
            return payload
        if isinstance(handle, AsyncFixture):
            return self._create_async_run_setup(handle)
        return self._create_sync_run_setup(handle)

    def run_setup_failure(self, handle: _RunFixtureHandle) -> RunFixtureFailure | None:
        """Let the host relay the cached original details, not the local wrapper."""
        slot = self._run.get(handle.key)
        if slot is not None and isinstance(failure := slot[1], RunFixtureFailure):
            return failure
        return None

    def _create_sync_run_setup(self, handle: Fixture[Any]) -> bytes:
        ensure_session_fixture_has_no_parameters(handle.key, handle.name)
        generator = handle.make()
        try:
            with (
                self._fixture_setup_scope(handle.key, handle.name, Scope.RUN) as step,
                self._run_setup_scope(handle.name),
                task_scope(generator),
            ):
                descriptor = _first_sync_value(step, generator)
            payload = self._serialize_run_descriptor(handle.name, descriptor)
        except BaseException as exc:
            failure = self._record_run_setup_failure(handle, generator, exc)
            if isinstance(failure, _RunFixtureInterruption):
                raise
        else:
            self._run[handle.key] = (generator, payload, handle.name)
            self._run_order.append(handle.key)
            return payload
        # Raise outside the handler so the original isn't retained as context.
        raise failure.to_error() from None

    def _create_async_run_setup(self, handle: AsyncFixture[Any]) -> Coroutine[bytes]:
        ensure_session_fixture_has_no_parameters(handle.key, handle.name)
        generator = handle.make()

        async def setup() -> bytes:
            try:
                with (
                    self._fixture_setup_scope(
                        handle.key, handle.name, Scope.RUN, attempt=pending
                    ) as step,
                    self._run_setup_scope(handle.name),
                ):
                    descriptor = await _first_async_value(step, generator)
                payload = self._serialize_run_descriptor(handle.name, descriptor)
            except BaseException as exc:
                failure = self._record_run_setup_failure(handle, driver, exc)
                if isinstance(exc, GeneratorExit) or isinstance(
                    failure, _RunFixtureInterruption
                ):
                    raise
            else:
                self._run[handle.key] = (driver, payload, handle.name)
                self._run_order.append(handle.key)
                return payload
            finally:
                _ = self._pending_run_tasks.pop(driver, None)
            raise failure.to_error() from None

        driver = AsyncFixtureDriver[bytes](handle.name, generator, setup)
        pending = _PendingAsyncFixtureSetup(driver)
        self._pending_run_tasks[driver] = pending
        self._run[handle.key] = (driver, pending, handle.name)
        return cast("Coroutine[bytes]", self._wait_setup(pending))

    def _record_run_setup_failure(
        self,
        handle: _RunFixtureHandle,
        generator: _FixtureGenerator,
        error: BaseException,
    ) -> _RunFixtureInterruption | RunFixtureFailure:
        """Retain cleanup ownership without relabeling interruption as publication."""
        failure: _RunFixtureInterruption | RunFixtureFailure
        if isinstance(error, (SystemExit, KeyboardInterrupt, *cancelled_errors())):
            failure = _RunFixtureInterruption(error)
        else:
            failure = RunFixtureFailure.capture(
                handle.name, error, fallback_site=_run_fixture_site(generator)
            )
        self._run[handle.key] = (generator, failure, handle.name)
        self._run_order.append(handle.key)
        return failure

    @staticmethod
    def _serialize_run_descriptor(name: str, descriptor: object) -> bytes:
        payload = dumps(descriptor, protocol=HIGHEST_PROTOCOL)
        if len(payload) > _MAX_RUN_DESCRIPTOR_BYTES:
            msg = (
                f"Run fixture {name} descriptor is {len(payload)} bytes; "
                f"the limit is {_MAX_RUN_DESCRIPTOR_BYTES} bytes"
            )
            raise FixtureError(msg)
        return payload

    def _load_session_sync[R](self, handle: Fixture[R]) -> R:
        slot = self._session.get(handle.key)
        if slot is not None:
            return cast("R", slot[1])
        ensure_session_fixture_has_no_parameters(handle.key, handle.name)
        gen = handle.make()
        with (
            self._fixture_setup_scope(handle.key, handle.name, Scope.SESSION) as step,
            self._session_setup_scope(handle.name),
            task_scope(gen),
        ):
            try:
                value = _first_sync_value(step, gen)
            finally:
                self._session_stack.append((handle.name, gen))
        self._session[handle.key] = (gen, value, handle.name)
        return value

    def _load_session_async[R](self, handle: AsyncFixture[R]) -> Coroutine[R]:
        slot = self._session.get(handle.key)
        if slot is None:
            ensure_session_fixture_has_no_parameters(handle.key, handle.name)
            agen = handle.make()
            return self._create_async_session_setup(handle.key, handle.name, agen)
        cached = slot[1]
        if isinstance(cached, _PendingAsyncFixtureSetup):
            return cast("Coroutine[R]", self._wait_setup(cached))
        return self._wrap_async_result(cast("R", cached))

    def _create_async_session_setup[R](
        self, key: object, name: str, agen: AsyncGenerator[R]
    ) -> Coroutine[R]:

        async def setup() -> R:
            setup_completed = False
            try:
                with (
                    self._fixture_setup_scope(
                        key, name, Scope.SESSION, attempt=pending
                    ) as step,
                    self._session_setup_scope(name),
                ):
                    result = await _first_async_value(step, agen)
                setup_completed = True
            finally:
                self._session_stack.append((name, driver))
                _ = self._pending_session_tasks.pop(driver, None)
                if not setup_completed:
                    self._session.pop(key, None)
            self._session[key] = (driver, result, name)
            return result

        driver = AsyncFixtureDriver(name, agen, setup)
        pending = _PendingAsyncFixtureSetup(driver)
        self._pending_session_tasks[driver] = pending
        self._session[key] = (driver, pending, name)
        return cast("Coroutine[R]", self._wait_setup(pending))

    def _wrap_async_result[R](self, result: R) -> Coroutine[R]:
        async def wrapper() -> R:
            return result

        return cast("Coroutine[R]", wrapper())

    @defer_cancellation
    async def teardown_function_fixtures(
        self, *, cleanup_timeout: float | None = None
    ) -> list[TeardownFailure]:
        """Tear down active function fixtures in first-in-last-out order."""
        timeout = (
            DEFAULT_CLEANUP_TIMEOUT_SECONDS
            if cleanup_timeout is None
            else cleanup_timeout
        )
        self._function_teardown_started = True
        self._tearing_down = True
        try:
            failures, dependents = await _cancel_pending_setups(
                self._pending_function_tasks,
                cleanup_timeout=timeout,
                abandoned=True,
            )
            dependents.update(self._cancelled_dependents)
            self._cancelled_dependents.clear()
            for name, generator in _teardown_order(self._function_stack, dependents):
                await _teardown_fixture_attempt(
                    name, generator, failures, cleanup_timeout=timeout, scope="function"
                )
            self._function_stack.clear()
            return failures
        finally:
            self._tearing_down = False

    @defer_cancellation
    async def teardown_session_fixtures(
        self, *, cleanup_timeout: float | None = None
    ) -> list[TeardownFailure]:
        """Tear down session fixtures in reverse setup order."""
        timeout = (
            DEFAULT_CLEANUP_TIMEOUT_SECONDS
            if cleanup_timeout is None
            else cleanup_timeout
        )
        self._session_closed = True
        self._tearing_down = True
        try:
            failures, dependents = await _cancel_pending_setups(
                self._pending_session_tasks, cleanup_timeout=timeout
            )
            for name, generator in _teardown_order(self._session_stack, dependents):
                await _teardown_fixture_attempt(
                    name, generator, failures, cleanup_timeout=timeout, scope="session"
                )
            self._session.clear()
            self._session_stack.clear()
            return failures
        finally:
            self._tearing_down = False

    @defer_cancellation
    async def teardown_run_fixtures(
        self, *, cleanup_timeout: float | None = None
    ) -> list[TeardownFailure]:
        """Tear down host-owned run fixtures in reverse dependency order."""
        timeout = (
            DEFAULT_CLEANUP_TIMEOUT_SECONDS
            if cleanup_timeout is None
            else cleanup_timeout
        )
        self._run_closed = True
        self._tearing_down = True
        try:
            failures, dependents = await _cancel_pending_setups(
                self._pending_run_tasks, cleanup_timeout=timeout
            )
            stack = [
                (name, generator)
                for generator, cached, name in (
                    self._run[key] for key in self._run_order
                )
                if not isinstance(cached, _PendingAsyncFixtureSetup)
            ]
            for name, generator in _teardown_order(stack, dependents):
                await _teardown_fixture_attempt(
                    name, generator, failures, cleanup_timeout=timeout, scope="run"
                )
            self._run.clear()
            self._run_copies.clear()
            self._run_order.clear()
            return failures
        finally:
            self._tearing_down = False


_current_registry: ContextVar[FixtureRegistry | None] = ContextVar(
    "snektest_fixture_registry", default=None
)
_current_test_lifetime: ContextVar[object | None] = ContextVar(
    "snektest_fixture_test_lifetime", default=None
)
_current_run_fixture_loader: ContextVar[_RunFixtureLoader | None] = ContextVar(
    "snektest_run_fixture_loader", default=None
)


def current_registry() -> FixtureRegistry:
    """Return the fixture registry for internal runner operations."""
    if (registry := _current_registry.get()) is None:
        msg = "No active fixture registry for this runner operation"
        raise UnreachableError(msg)
    return registry


def _inactive_fixture_error(name: str) -> FixtureError:
    return FixtureError(
        f"Fixture {name} requires an active Snektest test or fixture setup. "
        "During collection, pass the fixture function instead of calling it."
    )


def fixture_registry_for_call(name: str) -> FixtureRegistry:
    """Find the registry for a user-facing fixture acquisition."""
    if (registry := _current_registry.get()) is None:
        raise _inactive_fixture_error(name)
    return registry


def acquire_fixture[R](handle: Fixture[R] | AsyncFixture[R]) -> R | Coroutine[R]:
    """Acquire now for sync fixtures, and on await for async fixtures."""
    registry = fixture_registry_for_call(handle.name)
    lifetime = registry.fixture_call_lifetime(handle.name)
    if isinstance(handle, AsyncFixture):
        # A cached setup must not be able to hand off a function fixture's
        # coroutine and defer the invalid acquisition to a test's context.
        registry.ensure_dependency_scope(handle.scope, handle.name)
        # Do not start a driver or request publication until there's a waiter.
        return _acquire_async_fixture(
            registry, lifetime, cast("AsyncFixture[R]", handle)
        )
    return _load_fixture(registry, handle)


async def _acquire_async_fixture[R](
    registry: FixtureRegistry, lifetime: object | None, handle: AsyncFixture[R]
) -> R:
    if fixture_registry_for_call(handle.name) is not registry:
        raise _inactive_fixture_error(handle.name)
    registry.fixture_call_lifetime(handle.name, called_in=lifetime)
    return await cast("Coroutine[R]", _load_fixture(registry, handle))


def _load_fixture[R](
    registry: FixtureRegistry, handle: Fixture[R] | AsyncFixture[R]
) -> R | Coroutine[R]:
    if handle.scope == Scope.RUN:
        if (loader := _current_run_fixture_loader.get()) is not None:
            return cast("R | Coroutine[R]", loader(handle))
        return registry.load_run(handle)
    if handle.scope == Scope.SESSION:
        return registry.load_session(handle)
    return registry.load_function(handle)


@contextmanager
def without_fixture_registry() -> Generator[None]:
    """Prevent collection from borrowing a caller's fixture lifetime."""
    token = _current_registry.set(None)
    try:
        yield
    finally:
        _current_registry.reset(token)


@contextmanager
def use_run_fixture_loader(loader: _RunFixtureLoader) -> Generator[None]:
    """Route run fixture loads through a worker's coordinator connection."""
    token = _current_run_fixture_loader.set(loader)
    try:
        yield
    finally:
        _current_run_fixture_loader.reset(token)


@contextmanager
def use_registry(registry: FixtureRegistry) -> Generator[FixtureRegistry]:
    """Bind a fixture registry for the duration of a run."""
    token = _current_registry.set(registry)
    lifetime_token = _current_test_lifetime.set(None)
    loader_token = _current_run_fixture_loader.set(None)
    try:
        yield registry
    finally:
        _current_run_fixture_loader.reset(loader_token)
        _current_test_lifetime.reset(lifetime_token)
        _current_registry.reset(token)

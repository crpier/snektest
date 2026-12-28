"""Public test and fixture decorators."""

lazy import threading
lazy from collections.abc import AsyncGenerator, Callable, Generator
lazy from concurrent.futures import Future
lazy from contextlib import contextmanager
lazy from dataclasses import dataclass, field
lazy from functools import partial, update_wrapper, wraps
lazy from inspect import (
    Parameter,
    Signature,
    isasyncgenfunction,
    iscoroutinefunction,
    isgeneratorfunction,
)
lazy from types import CoroutineType, FunctionType
lazy from typing import Any, Literal, Never, Protocol, cast, overload
lazy from weakref import ref

lazy from hypothesis import given, is_hypothesis_test
lazy from hypothesis.strategies import SearchStrategy

lazy from snektest._call_shape import call_shape
lazy from snektest.annotations import (
    AsyncFixture,
    Coroutine,
    Fixture,
    FixtureScope,
    Scope,
)
lazy from snektest.fixtures import (
    acquire_fixture,
    ensure_session_fixture_has_no_parameters,
)
lazy from snektest.hypothesis_context import capture_example_context
lazy from snektest.models import _ExpectedFailureSignal, _SkipSignal
lazy from snektest.runtime import (
    cancelled_errors,
    run_sync,
    threadsafe_scheduler,
    timeout,
)
lazy from snektest.runtime_tasks import Task, cancellation_error, event, spawn
lazy from snektest.task_cleanup import (
    cancel_tasks,
    cleanup_budget,
    cleanup_failures,
    defer_cancellation,
)
lazy from snektest.utils import mark_test_function

type Marker = Literal["fast", "medium", "slow"]
"""Markers for test functions.

Markers describe the resources a test may use,
not how long it is expected to take.

`fast` means the test runs entirely in memory,
without IO, threads, or subprocesses.
`medium` means the test may use local IO or threads,
but not network IO or subprocesses.
`slow` means the test may use network IO, subprocesses,
or other expensive external resources.
"""


VALID_MARKERS: tuple[Marker, ...] = ("slow", "medium", "fast")


def _normalize_outcome_reason(reason: object) -> str:
    """Require explanations that remain useful in summaries and stored output."""
    if isinstance(reason, str) and reason and reason == reason.strip():
        return reason
    msg = "Outcome reason must be a non-empty, already-trimmed string"
    raise TypeError(msg)


def skip(reason: str) -> Never:
    """Stop the current test and report it as skipped with `reason`."""
    raise _SkipSignal(_normalize_outcome_reason(reason))


def xfail(reason: str) -> Never:
    """Stop the current test and report an expected failure with `reason`."""
    raise _ExpectedFailureSignal(_normalize_outcome_reason(reason))


type RunFixtureIdentity = tuple[str, str]
_run_fixture_catalog: dict[
    RunFixtureIdentity, Callable[[], Fixture[Any] | AsyncFixture[Any]]
] = {}


def _normalize_marker_entry(entry: object) -> str:
    if isinstance(entry, str) and entry in VALID_MARKERS:
        return entry
    msg = "Markers must be Marker literals"
    raise TypeError(msg)


def _normalize_markers(mark: object | None) -> tuple[str, ...]:
    if mark is None:
        return ()
    if mark in VALID_MARKERS:
        return (_normalize_marker_entry(mark),)
    msg = "Markers must be a single Marker literal"
    raise TypeError(msg)


def _normalize_mutex(mutex: object | None) -> str | None:
    """Validate one exact, non-empty command-local mutex name."""
    if mutex is None:
        return None
    if isinstance(mutex, str) and mutex and mutex == mutex.strip():
        return mutex
    msg = "Mutex must be a non-empty, already-trimmed string"
    raise TypeError(msg)


def _maybe_apply_hypothesis_settings(
    source: Callable[..., object],
    target: Callable[..., object],
) -> Callable[..., object]:
    """Propagate `@hypothesis.settings` applied to `source` onto `target`."""

    settings_obj = getattr(source, "_hypothesis_internal_use_settings", None)
    if settings_obj is None:
        return target

    settings_decorator = cast(
        "Callable[[Callable[..., object]], Callable[..., object]]",
        settings_obj,
    )
    return settings_decorator(target)


def _run_hypothesis(
    wrapper: Callable[..., object],
    strategies: tuple[SearchStrategy[Any], ...],
    run_one_example: Callable[..., None],
) -> None:
    """Run a source-less schema property with synthetic positional inputs."""

    def hypothesis_runner(*strategy_values: Any) -> None:
        run_one_example(*strategy_values)

    hypothesis_runner.__signature__ = Signature(  # ty: ignore[missing-attribute]
        [
            Parameter(f"arg{index}", Parameter.POSITIONAL_OR_KEYWORD)
            for index in range(len(strategies))
        ]
    )

    hypothesis_runner_wrapped = given(*strategies)(hypothesis_runner)
    runner = _maybe_apply_hypothesis_settings(wrapper, hypothesis_runner_wrapped)
    _ = runner()


def _property_signature(
    source: Callable[..., object],
    strategies: tuple[SearchStrategy[Any], ...],
    named_strategies: dict[str, SearchStrategy[Any]],
) -> Signature:
    name = getattr(source, "__qualname__", source)
    if strategies and named_strategies:
        msg = f"test_hypothesis for {name}: cannot mix positional and named strategies"
        raise TypeError(msg)
    if isgeneratorfunction(source) or isasyncgenfunction(source):
        msg = f"test_hypothesis for {name}: generator functions are not supported"
        raise TypeError(msg)
    if is_hypothesis_test(source):
        msg = f"test_hypothesis for {name}: cannot be combined with @hypothesis.given"
        raise TypeError(msg)
    for slot, strategy in (
        *enumerate(strategies, start=1),
        *named_strategies.items(),
    ):
        if not isinstance(strategy, SearchStrategy):
            msg = f"test_hypothesis for {name}: strategy {slot!r} must be a Hypothesis SearchStrategy"
            raise TypeError(msg)

    try:
        original = call_shape(source)
        _ = original.bind(*strategies, **named_strategies)
    except (TypeError, ValueError) as error:
        msg = f"test_hypothesis for {name}: {error}"
        raise TypeError(msg) from error

    if named_strategies:
        parameters = [
            parameter.replace(annotation=Parameter.empty, default=Parameter.empty)
            for name, parameter in original.parameters.items()
            if parameter.kind is Parameter.VAR_KEYWORD
            or (
                name in named_strategies
                and parameter.kind
                in (Parameter.POSITIONAL_OR_KEYWORD, Parameter.KEYWORD_ONLY)
            )
        ]
        return Signature(parameters)

    # Native positional given fills from the right and rejects defaults and
    # variadics. Give it one slot per strategy; the body still binds from the left.
    count = len(strategies)
    names = [
        parameter.name
        for parameter in original.parameters.values()
        if parameter.kind
        in (Parameter.POSITIONAL_ONLY, Parameter.POSITIONAL_OR_KEYWORD)
    ][:count]
    used = set(original.parameters)
    for index in range(len(names), count):
        name = f"arg{index}"
        while name in used:
            name += "_"
        used.add(name)
        names.append(name)
    return Signature(
        [Parameter(name, Parameter.POSITIONAL_OR_KEYWORD) for name in names]
    )


def _run_property(
    wrapper: Callable[[], object],
    strategies: tuple[SearchStrategy[Any], ...],
    named_strategies: dict[str, SearchStrategy[Any]],
    adapter_signature: Signature,
    run_one_example: Callable[..., Any],
) -> None:
    def hypothesis_runner(*args: Any, **kwargs: Any) -> Any:
        if named_strategies and args:
            # Hypothesis may pass positional-or-keyword slots positionally.
            # Forward by name so omitted defaults keep their original slots.
            return run_one_example(
                **dict(zip(adapter_signature.parameters, args, strict=False)), **kwargs
            )
        return run_one_example(*args, **kwargs)

    # Copy the effective native decorator metadata at execution, including
    # decorators above the Snektest wrapper. Keep the unwrap chain for source
    # identity without copying lazy annotations into the adapter.
    _ = update_wrapper(
        hypothesis_runner,
        wrapper,
        assigned=("__module__", "__name__", "__qualname__", "__doc__"),
    )
    hypothesis_runner.__signature__ = adapter_signature  # ty: ignore[missing-attribute]
    apply_given = given(**named_strategies) if named_strategies else given(*strategies)
    apply_given(hypothesis_runner)()


@dataclass
class _AsyncExampleState:
    """Loop-owned handoffs and tasks, plus a thread-visible stop signal."""

    active_tasks: set[Task[object]]
    handoffs: set[Future[object]]
    stopping: threading.Event
    cancellation: BaseException
    cleanup_attempt_finished: threading.Event = field(default_factory=threading.Event)

    def wait_for_example(self, done: Future[object]) -> object:
        """Worker-only wait, keeping BuildContext alive through async finalizers."""
        try:
            return done.result()
        except BaseException:
            if self.stopping.is_set():
                _ = self.cleanup_attempt_finished.wait()
            raise


def _run_async_example(
    submit: Callable[[Callable[[], object]], None],
    test_func: Callable[..., Coroutine[object] | None],
    *,
    state: _AsyncExampleState,
    strategy_values: tuple[Any, ...],
    param_values: tuple[Any, ...],
) -> object:
    """Run one async example while preserving all outcomes across the thread.

    Internal control flow and task cancellation may inherit directly from
    `BaseException`. Every outcome must complete `done`; otherwise the Hypothesis
    worker blocks during interpreter executor shutdown.
    """
    if state.stopping.is_set():
        raise state.cancellation
    done: Future[object] = Future()
    context = capture_example_context()

    def schedule() -> None:
        if state.stopping.is_set():
            done.set_exception(state.cancellation)
            return
        state.handoffs.add(done)
        try:
            res = cast(
                "Coroutine[object]",
                test_func(*strategy_values, *param_values),
            )
            task = spawn(context.run(res))
            state.active_tasks.add(task)
        except BaseException as exc:
            state.handoffs.discard(done)
            done.set_exception(exc)
            return

        def on_done(task: Task[object]) -> None:
            state.active_tasks.discard(task)
            state.handoffs.discard(done)
            try:
                result = task.result()
            except BaseException as exc:
                if not done.done():
                    done.set_exception(exc)
            else:
                if not done.done():
                    done.set_result(result)

        task.add_done_callback(on_done)

    submit(schedule)
    return state.wait_for_example(done)


async def _run_async_hypothesis(
    wrapper: Callable[[], object],
    test_func: Callable[..., Coroutine[object]],
    strategies: tuple[SearchStrategy[Any], ...],
    named_strategies: dict[str, SearchStrategy[Any]],
    adapter_signature: Signature,
) -> None:
    """Run Hypothesis in a worker and finish its unwind before cancellation."""
    submit = threadsafe_scheduler()
    worker_finished = event()
    state = _AsyncExampleState(
        active_tasks=set(),
        handoffs=set(),
        stopping=threading.Event(),
        cancellation=await cancellation_error(),
    )

    def run_one_example(*strategy_values: Any, **named_values: Any) -> object:
        return _run_async_example(
            submit,
            partial(test_func, **named_values) if named_values else test_func,
            state=state,
            strategy_values=strategy_values,
            param_values=(),
        )

    def run_hypothesis() -> None:
        try:
            _run_property(
                wrapper,
                strategies,
                named_strategies,
                adapter_signature,
                run_one_example,
            )
        finally:
            submit(worker_finished.set)

    @defer_cancellation
    async def finish_cancelled_examples() -> None:
        # Release handoffs before waiting for user coroutines to unwind.
        state.stopping.set()
        cleanup_error: BaseException | None = None
        try:
            for done in tuple(state.handoffs):
                if not done.done():
                    done.set_exception(state.cancellation)
            cleanup = await cancel_tasks(
                set(state.active_tasks), timeout=cleanup_budget.get()
            )
            if (failures := cleanup_failures.get()) is not None:
                failures.extend(cleanup.failures)
        except BaseException as error:
            cleanup_error = error
        finally:
            # Also retire after a failed cleanup budget, so a resistant task
            # cannot leave the Hypothesis worker waiting on this acknowledgement.
            state.cleanup_attempt_finished.set()
        try:
            async with timeout(cleanup_budget.get()):
                await worker_finished.wait()
        finally:
            # A failed drain must never downgrade an infrastructure fail-stop
            # to an ordinary timeout that could allow another case to start.
            if cleanup_error is not None:
                raise cleanup_error

    try:
        await run_sync(run_hypothesis)
    except cancelled_errors():
        state.stopping.set()
        await finish_cancelled_examples()
        raise


def test_hypothesis[R: Coroutine[None] | None](
    *strategies: SearchStrategy[Any],
    mark: Marker | None = None,
    mutex: str | None = None,
    **named_strategies: SearchStrategy[Any],
) -> Callable[[Callable[..., R]], Callable[[], R]]:
    """Register one sync or async property test using Hypothesis.

    Supply strategies either positionally (left to right) or by argument name.
    Hypothesis `@example`, `@seed`, and `@settings` work in either decorator order.
    """
    if not (strategies or named_strategies):
        msg = "test_hypothesis() requires at least one strategy"
        raise ValueError(msg)

    markers = _normalize_markers(mark)
    normalized_mutex = _normalize_mutex(mutex)

    def decorator(test_func: Callable[..., R]) -> Callable[[], R]:
        adapter_signature = _property_signature(test_func, strategies, named_strategies)
        # Draw named slots in declaration order, then the remaining **kwargs.
        ordered_strategies = {
            key: named_strategies[key]
            for key, parameter in adapter_signature.parameters.items()
            if key in named_strategies and parameter.kind is not Parameter.VAR_KEYWORD
        } | named_strategies
        if iscoroutinefunction(test_func):

            @wraps(test_func)
            async def async_wrapper() -> None:
                await _run_async_hypothesis(
                    async_wrapper,
                    test_func,
                    strategies,
                    ordered_strategies,
                    adapter_signature,
                )

            mark_test_function(async_wrapper, (), markers, normalized_mutex)
            return cast("Callable[[], R]", async_wrapper)

        @wraps(test_func)
        def sync_wrapper() -> None:
            _run_property(
                sync_wrapper,
                strategies,
                ordered_strategies,
                adapter_signature,
                test_func,
            )

        mark_test_function(sync_wrapper, (), markers, normalized_mutex)
        return cast("Callable[[], R]", sync_wrapper)

    return decorator


_FIXTURE_REGISTRATION = "_snektest_fixture_registration"
_MAX_REGISTRATION_ATTRIBUTES = 64


@dataclass(frozen=True, slots=True)
class _FixtureRegistration:
    wrapper: object
    body: object
    scope: str
    filename: str
    line: int
    name: str


# Acquire returns a native coroutine; keeping its concrete type lets checkers
# diagnose discarded fixture calls just as they do calls to async functions.
class _FunctionDecorator(Protocol):
    @overload
    def __call__[**P, T](self, func: Callable[P, Generator[T]]) -> Callable[P, T]: ...
    @overload
    def __call__[**P, T](
        self, func: Callable[P, AsyncGenerator[T]]
    ) -> Callable[P, CoroutineType[None, None, T]]: ...


class _CachedFixtureDecorator(Protocol):
    @overload
    def __call__[T](self, func: Callable[[], Generator[T]]) -> Callable[[], T]: ...
    @overload
    def __call__[T](
        self, func: Callable[[], AsyncGenerator[T]]
    ) -> Callable[[], CoroutineType[None, None, T]]: ...


def _register_run_fixture(
    function: Callable[..., object],
    make_handle: Callable[[], Fixture[Any] | AsyncFixture[Any]],
) -> None:
    if call_shape(function).parameters:
        msg = "Run fixtures cannot accept parameters"
        raise TypeError(msg)
    qualname = cast("str", getattr(function, "__qualname__", ""))
    if "." in qualname:
        msg = "Run fixtures must be defined at module scope"
        raise TypeError(msg)
    module = cast("str", getattr(function, "__module__", ""))
    identity = (module, qualname)
    existing = _run_fixture_catalog.get(identity)
    if existing is not None and getattr(existing, "__wrapped__", None) is not function:
        msg = f"Run fixture identity collision for {module}.{qualname}"
        raise TypeError(msg)
    # The host needs a recipe, not a call that loads a worker-local descriptor.
    _run_fixture_catalog[identity] = make_handle


def _normalize_fixture_scope(scope: object) -> FixtureScope:
    """Normalize supported literals to the public runtime scope enum."""
    if isinstance(scope, Scope):
        return scope
    if isinstance(scope, str):
        try:
            return Scope(scope)
        except ValueError:
            pass
    msg = "Fixture scope must be 'function', 'session', or 'run'"
    raise TypeError(msg)


@overload
def fixture[**P, T](func: Callable[P, Generator[T]]) -> Callable[P, T]: ...
@overload
def fixture[**P, T](
    func: Callable[P, AsyncGenerator[T]],
) -> Callable[P, CoroutineType[None, None, T]]: ...
@overload
def fixture(
    *, scope: Literal["session", Scope.SESSION, "run", Scope.RUN]
) -> _CachedFixtureDecorator: ...
@overload
def fixture(
    *, scope: Literal["function", Scope.FUNCTION] = ...
) -> _FunctionDecorator: ...
def fixture(
    func: Callable[..., Generator[Any]]
    | Callable[..., AsyncGenerator[Any]]
    | None = None,
    *,
    scope: Scope | Literal["function", "run", "session"] = Scope.FUNCTION,
) -> Any:
    """Turn a generator function into a callable runner-owned fixture.

    Call (and, for async fixtures, await) the decorated function for its yielded
    value. Function scope creates a fresh resource per call. Session fixtures
    are reused within one execution process. Module-level run fixtures publish
    a copied pickle descriptor. Session and run fixtures cannot take parameters.
    Outside the runner, use an ordinary (async) context manager instead.
    """

    normalized_scope = _normalize_fixture_scope(scope)

    def decorate(
        f: Callable[..., Generator[Any]] | Callable[..., AsyncGenerator[Any]],
    ) -> Callable[..., Any]:
        is_async = isasyncgenfunction(f)
        fixture_name = cast("str", getattr(f, "__name__", "fixture"))

        @wraps(f)
        def make_handle(*args: Any, **kwargs: Any) -> Fixture[Any] | AsyncFixture[Any]:
            if is_async:
                async_make = cast(
                    "Callable[[], AsyncGenerator[Any]]", lambda: f(*args, **kwargs)
                )
                return AsyncFixture(
                    make=async_make,
                    scope=normalized_scope,
                    key=f,
                    name=fixture_name,
                )
            sync_make = cast("Callable[[], Generator[Any]]", lambda: f(*args, **kwargs))
            return Fixture(
                make=sync_make,
                scope=normalized_scope,
                key=f,
                name=fixture_name,
            )

        if normalized_scope == Scope.RUN:
            _register_run_fixture(f, make_handle)

        @wraps(f)
        def acquire(*args: Any, **kwargs: Any) -> Any:
            if normalized_scope != Scope.FUNCTION and (args or kwargs):
                # Preserve the declaration diagnostic for an invalid session
                # fixture, rather than silently discarding arguments on cache hits.
                if normalized_scope == Scope.SESSION:
                    ensure_session_fixture_has_no_parameters(f, fixture_name)
                msg = f"Fixture {fixture_name} does not take arguments"
                raise TypeError(msg)
            return acquire_fixture(make_handle(*args, **kwargs))

        # Mark the exact acquire wrapper, not copies of its dictionary made by
        # functools.wraps. Avoid colliding with custom keys inherited from f.
        attributes = vars(acquire)
        if (
            type(f) is FunctionType
            and len(attributes) <= _MAX_REGISTRATION_ATTRIBUTES
            and all(type(key) is str for key in attributes)
        ):
            code = f.__code__
            attributes[_FIXTURE_REGISTRATION] = _FixtureRegistration(
                ref(acquire),
                f,
                normalized_scope.value,
                code.co_filename,
                code.co_firstlineno,
                code.co_name,
            )
        return acquire

    if func is not None:
        return decorate(func)
    return decorate


@contextmanager
def preserve_run_fixture_catalog() -> Generator[None]:
    """Local collection needs duplicate checks, not a persistent host catalog."""
    previous = get_run_fixture_catalog()
    try:
        yield
    finally:
        _run_fixture_catalog.clear()
        _run_fixture_catalog.update(previous)


def reset_run_fixture_catalog() -> None:
    """Forget registrations from an earlier in-process collection run."""
    _run_fixture_catalog.clear()


def get_run_fixture_catalog() -> dict[
    RunFixtureIdentity, Callable[[], Fixture[Any] | AsyncFixture[Any]]
]:
    """Return run fixtures registered while selected modules were imported."""
    return dict(_run_fixture_catalog)

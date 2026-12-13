from collections.abc import Awaitable, Callable, Collection, Sequence
from pathlib import Path
from typing import Any, Literal, Protocol, overload
from typing import no_type_check as test_typing

from hypothesis.strategies import SearchStrategy

from snektest._version import __version__ as __version__
from snektest.annotations import Coroutine, Scope
from snektest.assertions import (
    assert_eq,
    assert_false,
    assert_ge,
    assert_group_members,
    assert_gt,
    assert_in,
    assert_is,
    assert_is_none,
    assert_is_not,
    assert_is_not_none,
    assert_isinstance,
    assert_le,
    assert_len,
    assert_lt,
    assert_memory,
    assert_ne,
    assert_not_in,
    assert_not_isinstance,
    assert_raises,
    assert_raises_group,
    assert_true,
    fail,
)
from snektest.benchmark import assert_benchmark
from snektest.declarations import cases as cases
from snektest.declarations import test as test
from snektest.decorators import Marker
from snektest.decorators import fixture as fixture
from snektest.decorators import skip as skip
from snektest.decorators import xfail as xfail
from snektest.log_capture import LogCapture, capture_logs
from snektest.models import (
    AssertionFailure,
    BadRequestError,
    CollectionError,
    ExceptionDiagnostic,
    FixtureError,
    RunResult,
    SnektestError,
    TestResult,
    TestTimeoutError,
)
from snektest.runner import CollectedTest, CollectionResult, collect, run
from snektest.schema import (
    GraphQLFilter,
    GraphQLOperationSelector,
    SchemaAuthProvider,
    SchemaCheck,
    SchemaFilter,
    SchemaGenerationError,
    SchemaOperationSelector,
)
from snektest.temporary import temporary_directory
from snektest.type_contracts import assert_type_error as assert_type_error

__all__ = [
    "AssertionFailure",
    "BadRequestError",
    "CollectedTest",
    "CollectionError",
    "CollectionResult",
    "ExceptionDiagnostic",
    "FixtureError",
    "GraphQLFilter",
    "GraphQLOperationSelector",
    "LogCapture",
    "Marker",
    "RunResult",
    "SchemaAuthProvider",
    "SchemaCheck",
    "SchemaFilter",
    "SchemaGenerationError",
    "SchemaOperationSelector",
    "Scope",
    "SnektestError",
    "TestResult",
    "TestTimeoutError",
    "__version__",
    "assert_benchmark",
    "assert_eq",
    "assert_false",
    "assert_ge",
    "assert_group_members",
    "assert_gt",
    "assert_in",
    "assert_is",
    "assert_is_none",
    "assert_is_not",
    "assert_is_not_none",
    "assert_isinstance",
    "assert_le",
    "assert_len",
    "assert_lt",
    "assert_memory",
    "assert_ne",
    "assert_not_in",
    "assert_not_isinstance",
    "assert_raises",
    "assert_raises_group",
    "assert_true",
    "assert_type_error",
    "capture_logs",
    "cases",
    "collect",
    "fail",
    "fixture",
    "run",
    "skip",
    "temporary_directory",
    "test",
    "test_graphql",
    "test_hypothesis",
    "test_schema",
    "test_schema_workflow",
    "test_typing",
    "xfail",
]

type _PropertyResult = Coroutine[None] | None

class _PositionalPropertyDecorator[*Ts](Protocol):
    def __call__[R: _PropertyResult](
        self, test_func: Callable[[*Ts], R], /
    ) -> Callable[[], R]: ...

class _PropertyDecorator(Protocol):
    def __call__[R: _PropertyResult](
        self, test_func: Callable[..., R], /
    ) -> Callable[[], R]: ...

@overload
def test_hypothesis[T1](
    strategy1: SearchStrategy[T1],
    /,
    *,
    mark: Marker | None = None,
    mutex: str | None = None,
) -> _PositionalPropertyDecorator[T1]: ...
@overload
def test_hypothesis[T1, T2](
    strategy1: SearchStrategy[T1],
    strategy2: SearchStrategy[T2],
    /,
    *,
    mark: Marker | None = None,
    mutex: str | None = None,
) -> _PositionalPropertyDecorator[T1, T2]: ...
@overload
def test_hypothesis[T1, T2, T3](
    strategy1: SearchStrategy[T1],
    strategy2: SearchStrategy[T2],
    strategy3: SearchStrategy[T3],
    /,
    *,
    mark: Marker | None = None,
    mutex: str | None = None,
) -> _PositionalPropertyDecorator[T1, T2, T3]: ...
@overload
def test_hypothesis[T1, T2, T3, T4](
    strategy1: SearchStrategy[T1],
    strategy2: SearchStrategy[T2],
    strategy3: SearchStrategy[T3],
    strategy4: SearchStrategy[T4],
    /,
    *,
    mark: Marker | None = None,
    mutex: str | None = None,
) -> _PositionalPropertyDecorator[T1, T2, T3, T4]: ...
@overload
def test_hypothesis[T1, T2, T3, T4, T5](
    strategy1: SearchStrategy[T1],
    strategy2: SearchStrategy[T2],
    strategy3: SearchStrategy[T3],
    strategy4: SearchStrategy[T4],
    strategy5: SearchStrategy[T5],
    /,
    *,
    mark: Marker | None = None,
    mutex: str | None = None,
) -> _PositionalPropertyDecorator[T1, T2, T3, T4, T5]: ...
@overload
def test_hypothesis[T1, T2, T3, T4, T5, T6](
    strategy1: SearchStrategy[T1],
    strategy2: SearchStrategy[T2],
    strategy3: SearchStrategy[T3],
    strategy4: SearchStrategy[T4],
    strategy5: SearchStrategy[T5],
    strategy6: SearchStrategy[T6],
    /,
    *,
    mark: Marker | None = None,
    mutex: str | None = None,
) -> _PositionalPropertyDecorator[T1, T2, T3, T4, T5, T6]: ...
@overload
def test_hypothesis(
    strategy1: SearchStrategy[Any],
    strategy2: SearchStrategy[Any],
    strategy3: SearchStrategy[Any],
    strategy4: SearchStrategy[Any],
    strategy5: SearchStrategy[Any],
    strategy6: SearchStrategy[Any],
    strategy7: SearchStrategy[Any],
    /,
    *strategies: SearchStrategy[Any],
    mark: Marker | None = None,
    mutex: str | None = None,
) -> _PropertyDecorator: ...
@overload
def test_hypothesis(
    *,
    mark: Marker | None = None,
    mutex: str | None = None,
    **named_strategies: SearchStrategy[Any],
) -> _PropertyDecorator: ...

type _SchemaInput[T] = T | Callable[[], T | Awaitable[T]]

def test_graphql(
    schema_path: str | Path,
    *,
    url: _SchemaInput[str],
    headers: _SchemaInput[dict[str, str]] | None = None,
    allow_mutations: bool = False,
    auth: type[SchemaAuthProvider] | None = None,
    checks: Sequence[SchemaCheck] = (),
    operations: GraphQLFilter | None = None,
    request_timeout: float = 10.0,
    mark: Marker | None = None,
) -> Callable[
    [Callable[[], Coroutine[None] | None]],
    Callable[[], Coroutine[None]],
]: ...
def test_schema(
    schema_path: str | Path,
    *,
    base_url: _SchemaInput[str],
    headers: _SchemaInput[dict[str, str]] | None = None,
    auth: type[SchemaAuthProvider] | None = None,
    checks: Sequence[SchemaCheck] = (),
    generation: Literal["positive", "negative"] = "positive",
    expected_statuses: Collection[int] | None = None,
    operations: SchemaFilter | None = None,
    request_timeout: float = 10.0,
    mark: Marker | None = None,
) -> Callable[
    [Callable[[], Coroutine[None] | None]],
    Callable[[], Coroutine[None]],
]: ...
def test_schema_workflow(
    schema_path: str | Path,
    *,
    base_url: _SchemaInput[str],
    headers: _SchemaInput[dict[str, str]] | None = None,
    auth: type[SchemaAuthProvider] | None = None,
    checks: Sequence[SchemaCheck] = (),
    operations: SchemaFilter | None = None,
    request_timeout: float = 10.0,
    mark: Marker | None = None,
) -> Callable[
    [Callable[[], Coroutine[None] | None]],
    Callable[[], Coroutine[None]],
]: ...

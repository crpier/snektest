"""Optional API contract testing powered by Schemathesis."""

from __future__ import annotations

lazy from collections.abc import Awaitable, Callable, Collection, Sequence
lazy from dataclasses import dataclass
lazy from functools import wraps
lazy from importlib import import_module
lazy from inspect import isawaitable
lazy from json import JSONDecodeError, loads
lazy from pathlib import Path
lazy from re import fullmatch
lazy from types import ModuleType
lazy from typing import Any, Literal, Protocol, TypeIs, cast
lazy from urllib.parse import urlsplit

lazy from hypothesis.errors import Unsatisfiable

lazy from snektest.annotations import Coroutine
lazy from snektest.decorators import (
    Marker,
    _normalize_markers,  # pyright: ignore[reportPrivateUsage]
    _run_hypothesis,  # pyright: ignore[reportPrivateUsage]
)
lazy from snektest.import_policy import initializing_imports
lazy from snektest.models import AssertionFailure, BadRequestError, Param, SnektestError
lazy from snektest.runtime import run_sync
lazy from snektest.utils import mark_test_function


class SchemaAuthProvider(Protocol):
    """Structural type implemented by native Schemathesis auth providers."""

    def get(self, case: Any, context: Any) -> Any | None:
        """Return authentication data for a generated case."""
        ...

    def set(self, case: Any, data: Any, context: Any) -> None:
        """Apply authentication data to a generated case."""
        ...


type SchemaCheck = Callable[[Any, Any, Any], bool | None]

_MIN_CLIENT_ERROR_STATUS = 400
_MAX_CLIENT_ERROR_STATUS = 500


class SchemaGenerationError(SnektestError):
    """Raised when a selected operation cannot produce the requested cases."""


@dataclass(frozen=True, slots=True)
class SchemaOperationSelector:
    """Match operations whose defined fields all match.

    Multiple selectors in a `SchemaFilter` are alternatives. For example,
    `SchemaOperationSelector(path="/users", method="GET")` selects only that
    method and path combination.
    """

    method: str | None = None
    operation_id: str | None = None
    path: str | None = None
    tag: str | None = None

    def __post_init__(self) -> None:
        if all(
            criterion is None
            for criterion in (self.method, self.operation_id, self.path, self.tag)
        ):
            msg = "SchemaOperationSelector requires at least one matching criterion"
            raise BadRequestError(msg)


@dataclass(frozen=True, slots=True)
class SchemaFilter:
    """Select OpenAPI operations before generating cases or workflows.

    Include selectors are alternatives, exclude selectors always take
    precedence, and `exclude_deprecated` removes deprecated operations.

    ```python
    SchemaFilter(
        exclude=(SchemaOperationSelector(tag="internal"),),
        exclude_deprecated=True,
    )
    ```
    """

    exclude: tuple[SchemaOperationSelector, ...] = ()
    exclude_deprecated: bool = False
    include: tuple[SchemaOperationSelector, ...] = ()


@dataclass(frozen=True, slots=True)
class GraphQLOperationSelector:
    """Match an exact root field, operation kind, or both.

    `GraphQLOperationSelector(kind="query", field="user")` selects the `user`
    field on the query root, including schemas with a custom root type name.
    """

    field: str | None = None
    kind: Literal["query", "mutation"] | None = None

    def __post_init__(self) -> None:
        if self.kind is None and self.field is None:
            msg = "GraphQLOperationSelector requires a kind or field"
            raise BadRequestError(msg)
        if self.kind is not None and self.kind not in {"query", "mutation"}:
            msg = "GraphQL operation kind must be query or mutation"
            raise BadRequestError(msg)
        if (
            self.field is not None
            and fullmatch(r"[_A-Za-z][_0-9A-Za-z]*", self.field) is None
        ):
            msg = "GraphQL field must be an exact root field name"
            raise BadRequestError(msg)


@dataclass(frozen=True, slots=True)
class GraphQLFilter:
    """Select root fields before generation; excludes take precedence.

    Selectors combine their kind and field with AND; tuples are OR sets.
    An empty include tuple includes every otherwise eligible operation.
    Selecting mutations still requires `allow_mutations=True` on the decorator.
    """

    exclude: tuple[GraphQLOperationSelector, ...] = ()
    include: tuple[GraphQLOperationSelector, ...] = ()


def _validate_schema_generation(
    generation: str, expected_statuses: Collection[int] | None
) -> None:
    """Reject invalid modes and status restrictions that would be ignored."""
    if generation not in ("positive", "negative"):
        msg = (
            'test_schema generation must be "positive" or "negative"; '
            f"got {generation!r}"
        )
        raise BadRequestError(msg)
    if generation == "positive" and expected_statuses is not None:
        msg = (
            'test_schema expected_statuses requires generation="negative"; '
            "omit expected_statuses for positive generation"
        )
        raise BadRequestError(msg)


def _negative_statuses(expected_statuses: object) -> tuple[int, ...]:
    if expected_statuses is None:
        return tuple(range(_MIN_CLIENT_ERROR_STATUS, _MAX_CLIENT_ERROR_STATUS))
    if not isinstance(expected_statuses, Collection):
        msg = "expected_statuses must be a non-empty collection of 4xx integers"
        raise BadRequestError(msg)
    statuses: list[int] = []
    for status in expected_statuses:
        if (
            not isinstance(status, int)
            or not _MIN_CLIENT_ERROR_STATUS <= status < _MAX_CLIENT_ERROR_STATUS
        ):
            msg = (
                "negative schema generation expected statuses must all be 4xx integers"
            )
            raise BadRequestError(msg)
        statuses.append(status)
    if not statuses:
        msg = "negative schema generation requires at least one expected status"
        raise BadRequestError(msg)
    return tuple(statuses)


def _schema_config(
    schemathesis: Any,
    request_timeout: float,
    *,
    generation: Literal["positive", "negative"] = "positive",
    expected_statuses: Collection[int] | None = None,
) -> Any:
    """Limit validation to Snektest's documented default contract checks."""
    checks: dict[str, object] = {
        "enabled": False,
        "not_a_server_error": {"enabled": True},
        "response_schema_conformance": {"enabled": True},
    }
    if generation == "negative":
        checks.update(
            {
                "negative_data_rejection": {
                    "enabled": True,
                    "expected-statuses": _negative_statuses(expected_statuses),
                },
                "status_code_conformance": {"enabled": True},
            }
        )
    return schemathesis.Config.from_dict(
        {
            "checks": checks,
            "request-timeout": request_timeout,
        }
    )


def _register_auth(schema: Any, auth: type[SchemaAuthProvider] | None) -> None:
    """Scope a native Schemathesis auth provider to this loaded schema."""
    if auth is not None:
        _ = schema.auth()(auth)


def _apply_operation_filter(schema: Any, operation_filter: SchemaFilter | None) -> Any:
    """Apply selectors before collection so workflow links use the same subset."""
    if operation_filter is None:
        return schema
    for selector in operation_filter.include:
        schema = schema.include(
            method=selector.method.upper() if selector.method is not None else None,
            operation_id=selector.operation_id,
            path=selector.path,
            tag=selector.tag,
        )
    for selector in operation_filter.exclude:
        schema = schema.exclude(
            method=selector.method.upper() if selector.method is not None else None,
            operation_id=selector.operation_id,
            path=selector.path,
            tag=selector.tag,
        )
    if operation_filter.exclude_deprecated:
        schema = schema.exclude(deprecated=True)
    return schema


def _load_optional_module(
    module_name: str,
    *,
    importer: Callable[[str], ModuleType] = import_module,
) -> ModuleType:
    """Load an optional schema dependency with an actionable installation error."""
    try:
        return importer(module_name)
    except ModuleNotFoundError as exc:
        if exc.name != module_name:
            raise
        msg = "Schema contract testing requires the optional schema dependencies; install `snektest[schema]`"
        raise BadRequestError(msg) from exc


def _collect_operations(schema: Any) -> list[Any]:
    """Collect through Schemathesis's filter-aware result iterator."""
    result_module = _load_optional_module("schemathesis.core.result")
    collected_operations: list[Any] = []
    for operation_result in schema.get_all_operations():
        if isinstance(operation_result, result_module.Ok):
            collected_operations.append(operation_result.ok())
        else:
            raise operation_result.err()
    return collected_operations


def _load_graphql_schema(
    schemathesis: Any, schema_path: str | Path, *, config: Any
) -> Any:
    """Normalize saved introspection responses without fetching the endpoint."""
    path = Path(schema_path)
    document = path.read_text(encoding="utf-8-sig")
    try:
        introspection = loads(document)
    except JSONDecodeError:
        if path.suffix.lower() == ".json" or document.lstrip().startswith(("{", "[")):
            msg = f"GraphQL schema `{schema_path}` contains invalid introspection JSON"
            raise BadRequestError(msg) from None
        schema = schemathesis.graphql.from_file(document, config=config)
    else:
        if not isinstance(introspection, dict):
            msg = f"GraphQL schema `{schema_path}` must contain an introspection object"
            raise BadRequestError(msg)
        if introspection.get("errors"):
            msg = f"GraphQL schema `{schema_path}` contains introspection errors; export a successful response"
            raise BadRequestError(msg)
        introspection = introspection.get("data", introspection)
        if not isinstance(introspection, dict) or not isinstance(
            introspection.get("__schema"), dict
        ):
            msg = f"GraphQL schema `{schema_path}` requires __schema or data.__schema"
            raise BadRequestError(msg)
        schema = schemathesis.graphql.from_dict(introspection, config=config)
    schema.location = path.absolute().as_uri()
    return schema


def _collect_graphql_operations(
    schema: Any, operation_filter: GraphQLFilter | None, *, allow_mutations: bool
) -> list[Any]:
    """Apply the mutation safety gate before user selectors, preserving SDL order."""

    def matches(selector: GraphQLOperationSelector, operation: Any) -> bool:
        kind = "query" if operation.definition.is_query else "mutation"
        return (selector.kind is None or selector.kind == kind) and (
            selector.field is None or selector.field == operation.definition.field_name
        )

    selected: list[Any] = []
    for operation in _collect_operations(schema):
        if not operation.definition.is_query and (
            not allow_mutations or not operation.definition.is_mutation
        ):
            continue
        if operation_filter is not None:
            if operation_filter.include and not any(
                matches(selector, operation) for selector in operation_filter.include
            ):
                continue
            if any(
                matches(selector, operation) for selector in operation_filter.exclude
            ):
                continue
        selected.append(operation)
    return selected


type _SchemaInput[T] = T | Callable[[], T | Awaitable[T]]


async def _provide(provider: Callable[[], object]) -> object:
    """Call the provider on the test loop and await its result at most once."""
    result = provider()
    return await result if isawaitable(result) else result


async def _resolve_url(source: _SchemaInput[str]) -> str:
    url = (
        await _provide(source)
        if callable(source) and not isinstance(source, str)
        else source
    )
    if not isinstance(url, str):
        msg = "Expected a URL string or a zero-argument provider returning a URL string"
        raise BadRequestError(msg)
    return url


def _is_header_dict(value: object) -> TypeIs[dict[str, str]]:
    return isinstance(value, dict) and all(
        isinstance(key, str) and isinstance(item, str) for key, item in value.items()
    )


async def _resolve_headers(
    source: _SchemaInput[dict[str, str]] | None,
) -> dict[str, str] | None:
    if source is None:
        return None
    headers = (
        await _provide(source)
        if callable(source) and not isinstance(source, dict)
        else source
    )
    if not _is_header_dict(headers):
        msg = "Expected a dictionary of string headers or a zero-argument provider returning one"
        raise BadRequestError(msg)
    return headers


def _graphql_failure_description(error: BaseException, server_error: type) -> str:
    # Native group/curl diagnostics can contain credentials.
    details: list[str] = []
    for failure in cast("Any", error).exceptions:
        detail = f"{failure.title}: {failure.message}".rstrip(": ")
        if isinstance(failure, server_error):
            detail += f" (HTTP {failure.status_code})"
        details.append(detail)
    return "\n".join(details)


def _graphql_response_problem(response: Any) -> str | None:
    """Report server and envelope failures without assuming well-formed errors."""
    if response.status_code >= _MAX_CLIENT_ERROR_STATUS:
        return f"Server error (HTTP {response.status_code})"
    try:
        payload = response.json()
    except JSONDecodeError, UnicodeDecodeError:
        return "GraphQL response is not valid JSON"
    if not isinstance(payload, dict):
        return "GraphQL response is not a JSON object"
    errors = payload.get("errors")
    if errors is not None and errors != []:
        if isinstance(errors, list) and isinstance(errors[0], dict):
            message = errors[0].get("message")
            if isinstance(message, str):
                return f"GraphQL response contains errors: {message}"
        return "GraphQL response contains errors"
    return None


@initializing_imports()
def test_graphql(  # noqa: PLR0913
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
]:
    """Generate positive HTTP operations from local SDL or introspection JSON.

    Each selected root field becomes one parameter case. Mutations require
    `allow_mutations=True`; subscriptions are excluded. The decorated body is
    metadata-only. HTTP server errors and GraphQL errors fail, including errors
    returned with HTTP 200 or partial data.
    Returned field types are not comprehensively checked against the SDL.
    Pass the URL and headers as values or zero-argument sync/async providers,
    such as fixture functions. Providers resolve once per case on the test loop
    before native auth providers and checks run in the Hypothesis worker thread.
    """
    if not isinstance(allow_mutations, bool):
        msg = "allow_mutations must be a bool; use True to enable mutations explicitly"
        raise BadRequestError(msg)
    schemathesis = _load_optional_module("schemathesis")
    failures_module = _load_optional_module("schemathesis.core.failures")
    # The optional dependency exposes its exception class only at runtime.
    failure_group_type = cast("type[BaseException]", failures_module.FailureGroup)

    def check_graphql_response(_context: Any, response: Any, case: Any) -> None:
        # Use a native failure so simultaneous user check failures survive too.
        problem = _graphql_response_problem(response)
        if problem is not None:
            raise failures_module.Failure(
                operation=case.operation.label, title=problem, message=""
            )

    schema = _load_graphql_schema(
        schemathesis,
        schema_path,
        config=schemathesis.Config.from_dict(
            {
                # The native server check assumes well-formed messages, paths
                # and locations. Check HTTP status and the envelope together.
                "checks": {"enabled": False},
                "request-timeout": request_timeout,
            }
        ),
    )
    _register_auth(schema, auth)
    additional_checks = list(checks)
    collected_operations = _collect_graphql_operations(
        schema, operations, allow_mutations=allow_mutations
    )
    if not collected_operations:
        msg = (
            f"GraphQL schema `{schema_path}` selected no root fields; "
            "check operations filters and allow_mutations (mutations are disabled by default)"
        )
        raise BadRequestError(msg)
    markers = _normalize_markers(mark)
    operation_params = [
        Param(value=operation, name=str(operation.label))
        for operation in collected_operations
    ]

    def decorator(
        test_func: Callable[[], Coroutine[None] | None],
    ) -> Callable[[], Coroutine[None]]:
        @wraps(test_func)
        async def wrapper(operation: Any) -> None:
            resolved_url = await _resolve_url(url)
            resolved_headers = await _resolve_headers(headers)
            endpoint = urlsplit(resolved_url)
            if endpoint.scheme not in {"http", "https"} or not endpoint.netloc:
                msg = "test_graphql url must be an absolute HTTP or HTTPS endpoint"
                raise BadRequestError(msg)

            def run_one_example(case: Any) -> None:
                # Local schemas have no endpoint path; preserve the supplied URL.
                case.path = endpoint.path or "/"
                try:
                    case.call_and_validate(
                        base_url=resolved_url,
                        headers=resolved_headers,
                        checks=[check_graphql_response],
                        additional_checks=additional_checks,
                    )
                except failure_group_type as exc:
                    description = _graphql_failure_description(
                        exc, failures_module.ServerError
                    )
                    msg = f"{operation.label}\n{description}\nGenerated query:\n{case.body}"
                    raise AssertionFailure(msg) from None

            await run_sync(
                _run_hypothesis,
                wrapper,
                (operation.as_strategy(),),
                run_one_example,
            )

        mark_test_function(wrapper, (operation_params,), markers)
        # Collection injects the operation parameter, as for test_schema.
        return cast("Callable[[], Coroutine[None]]", wrapper)

    return decorator


@initializing_imports()
def test_schema(  # noqa: PLR0913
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
]:
    """Generate one OpenAPI contract test per operation.

    The decorated function supplies the test name and Hypothesis settings; its
    body is not called. Pass `base_url` and `headers` as values or zero-argument
    sync/async providers called once per case on the test loop. Native Schemathesis
    auth providers and checks extend request authentication and response validation.
    Negative generation requires an allowed, documented 4xx response for each
    schema-violating request. Only use `expected_statuses` with
    `generation="negative"`; omit it to allow all documented 4xx statuses.
    Unknown generation modes and status restrictions in positive mode raise
    `BadRequestError` during collection, before loading the engine or schema.
    """
    _validate_schema_generation(generation, expected_statuses)
    schemathesis = _load_optional_module("schemathesis")
    failures_module = _load_optional_module("schemathesis.core.failures")
    failure_group_type = cast("type[BaseException]", failures_module.FailureGroup)
    schema = schemathesis.openapi.from_path(
        schema_path,
        config=_schema_config(
            schemathesis,
            request_timeout,
            generation=generation,
            expected_statuses=expected_statuses,
        ),
    )
    schema = _apply_operation_filter(schema, operations)
    _register_auth(schema, auth)
    additional_checks = list(checks)
    collected_operations = _collect_operations(schema)
    if not collected_operations:
        if operations is None:
            msg = f"OpenAPI schema `{schema_path}` contains no operations"
        else:
            msg = (
                f"Operation filter selected no operations from OpenAPI schema "
                f"`{schema_path}`"
            )
        raise BadRequestError(msg)

    markers = _normalize_markers(mark)
    generation_mode = schemathesis.GenerationMode(generation)
    operation_params = [
        Param(
            value=operation,
            name=(
                cast("str", operation.label)
                if generation == "positive"
                else f"negative {operation.label}"
            ),
        )
        for operation in collected_operations
    ]

    def decorator(
        test_func: Callable[[], Coroutine[None] | None],
    ) -> Callable[[], Coroutine[None]]:
        @wraps(test_func)
        async def wrapper(operation: Any) -> None:
            resolved_base_url = await _resolve_url(base_url)
            resolved_headers = await _resolve_headers(headers)

            def run_one_example(case: Any) -> None:
                try:
                    _ = case.call_and_validate(
                        base_url=resolved_base_url,
                        headers=resolved_headers,
                        additional_checks=additional_checks,
                    )
                except failure_group_type as exc:
                    raise AssertionFailure(str(exc)) from None

            def run_hypothesis() -> None:
                try:
                    _run_hypothesis(
                        wrapper,
                        (operation.as_strategy(generation_mode=generation_mode),),
                        run_one_example,
                    )
                except Unsatisfiable as exc:
                    if generation != "negative":
                        raise
                    msg = (
                        f"Could not generate schema-violating requests for "
                        f"`{operation.label}`. The operation may have no negatable "
                        "request constraints; exclude it with `SchemaFilter`."
                    )
                    raise SchemaGenerationError(msg) from exc

            await run_sync(run_hypothesis)

        mark_test_function(wrapper, (operation_params,), markers)
        return cast("Callable[[], Coroutine[None]]", wrapper)

    return decorator


@initializing_imports()
def test_schema_workflow(  # noqa: C901, PLR0913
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
]:
    """Generate linked OpenAPI operation sequences as one stateful test.

    Schemathesis discovers explicit OpenAPI links and inferred producer-consumer
    relationships. Hypothesis settings on the decorated function control the
    number and length of generated workflows; the function body is not called.
    URL and header providers are called once for the whole case, not each step.
    """
    schemathesis = _load_optional_module("schemathesis")
    failures_module = _load_optional_module("schemathesis.core.failures")
    errors_module = _load_optional_module("schemathesis.core.errors")
    failure_group_type = cast("type[BaseException]", failures_module.FailureGroup)
    invalid_state_machine_type = cast(
        "type[BaseException]",
        errors_module.InvalidStateMachine,
    )
    schema = schemathesis.openapi.from_path(
        schema_path,
        config=_schema_config(schemathesis, request_timeout),
    )
    schema = _apply_operation_filter(schema, operations)
    _register_auth(schema, auth)
    try:
        base_state_machine = schema.as_state_machine()
    except invalid_state_machine_type as exc:
        msg = f"Invalid OpenAPI workflow links in `{schema_path}`:\n\n{exc}"
        raise BadRequestError(msg) from exc
    if not base_state_machine.bundles:
        if operations is None:
            msg = (
                f"OpenAPI schema `{schema_path}` contains no usable workflow links. "
                "Define OpenAPI links between producer and consumer operations, or add "
                "response and parameter schemas from which Schemathesis can infer them."
            )
        else:
            msg = (
                f"Operation filter left no usable workflow links in OpenAPI schema "
                f"`{schema_path}`. Keep both the producer and consumer operation for "
                "at least one link."
            )
        raise BadRequestError(msg)
    additional_checks = list(checks)
    markers = _normalize_markers(mark)

    def decorator(
        test_func: Callable[[], Coroutine[None] | None],
    ) -> Callable[[], Coroutine[None]]:
        @wraps(test_func)
        async def wrapper() -> None:
            resolved_base_url = await _resolve_url(base_url)
            resolved_headers = await _resolve_headers(headers)
            workflow_steps: list[str] = []

            class Workflow(base_state_machine):
                def setup(self) -> None:
                    workflow_steps.clear()

                def call(self, case: Any, **kwargs: Any) -> Any:
                    workflow_steps.append(
                        f"{case.method.upper()} {case.formatted_path}"
                    )
                    response = case.call(**kwargs)
                    workflow_steps[-1] += f" -> {response.status_code}"
                    return response

                def get_call_kwargs(self, _case: Any) -> dict[str, Any]:
                    return {
                        "base_url": resolved_base_url,
                        "headers": resolved_headers,
                    }

                def validate_response(
                    self,
                    response: Any,
                    case: Any,
                    _additional_checks: list[SchemaCheck] | None = None,
                    **kwargs: Any,
                ) -> None:
                    case.validate_response(
                        response,
                        additional_checks=additional_checks,
                        transport_kwargs=kwargs,
                    )

            hypothesis_settings = getattr(
                cast("Any", wrapper),
                "_hypothesis_internal_use_settings",
                None,
            )
            try:
                await run_sync(
                    Workflow.run,
                    settings=hypothesis_settings,
                )
            except failure_group_type as exc:
                rendered_steps = "\n".join(
                    f"{index}. {step}"
                    for index, step in enumerate(workflow_steps, start=1)
                )
                message = f"{exc}\n\nMinimized workflow:\n{rendered_steps}"
                raise AssertionFailure(message) from None

        mark_test_function(wrapper, (), markers)
        return cast("Callable[[], Coroutine[None]]", wrapper)

    return decorator

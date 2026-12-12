"""GraphQL collection filters and mutation safety without network access."""

import asyncio
from json import dumps
from pathlib import Path

from graphql import build_schema, introspection_from_schema

from snektest import (
    BadRequestError,
    GraphQLFilter,
    GraphQLOperationSelector,
    assert_eq,
    assert_in,
    assert_not_in,
    assert_raises,
    cases,
    temporary_directory,
    test,
    test_graphql,
)
from snektest.utils import get_test_function_params


async def _write_schema(directory: Path) -> Path:
    schema_path = directory / "schema.graphql"
    _ = await asyncio.to_thread(
        schema_path.write_text,
        "schema { query: Read mutation: Write subscription: Stream }\n"
        "type Read { shared: String health: String }\n"
        "type Write { shared: String erase: Boolean }\n"
        "type Stream { shared: String }\n",
    )
    return schema_path


@cases(mark="medium")
async def test_graphql_selection(
    operation_filter: GraphQLFilter | None,
    *,
    allow_mutations: bool,
    expected_names: list[str],
) -> None:
    """Filters use semantic kinds even when root type names are customized."""
    directory = temporary_directory()
    schema_path = await _write_schema(directory)

    decorate = await asyncio.to_thread(
        test_graphql,
        schema_path,
        url="http://127.0.0.1:1/graphql",
        operations=operation_filter,
        allow_mutations=allow_mutations,
    )

    @decorate
    async def contract() -> None:
        """Collect only; no endpoint needs to exist."""

    assert_eq(list(get_test_function_params(contract)), expected_names)


test_graphql_selection.case(
    "default",
    None,
    allow_mutations=False,
    expected_names=["Read.shared", "Read.health"],
)
test_graphql_selection.case(
    "mutation-opt-in",
    None,
    allow_mutations=True,
    expected_names=["Read.shared", "Read.health", "Write.shared", "Write.erase"],
)
test_graphql_selection.case(
    "empty-filter",
    GraphQLFilter(),
    allow_mutations=False,
    expected_names=["Read.shared", "Read.health"],
)
test_graphql_selection.case(
    "field-across-kinds",
    GraphQLFilter(include=(GraphQLOperationSelector(field="shared"),)),
    allow_mutations=True,
    expected_names=["Read.shared", "Write.shared"],
)
test_graphql_selection.case(
    "kind-field-and",
    GraphQLFilter(include=(GraphQLOperationSelector(field="shared", kind="mutation"),)),
    allow_mutations=True,
    expected_names=["Write.shared"],
)
test_graphql_selection.case(
    "mutation-only",
    GraphQLFilter(include=(GraphQLOperationSelector(kind="mutation"),)),
    allow_mutations=True,
    expected_names=["Write.shared", "Write.erase"],
)
test_graphql_selection.case(
    "include-or-schema-order",
    GraphQLFilter(
        include=(
            GraphQLOperationSelector(field="erase"),
            GraphQLOperationSelector(field="health"),
        )
    ),
    allow_mutations=True,
    expected_names=["Read.health", "Write.erase"],
)
test_graphql_selection.case(
    "excludes-win",
    GraphQLFilter(
        include=(
            GraphQLOperationSelector(field="shared"),
            GraphQLOperationSelector(kind="query"),
        ),
        exclude=(
            GraphQLOperationSelector(kind="mutation"),
            GraphQLOperationSelector(field="health"),
        ),
    ),
    allow_mutations=True,
    expected_names=["Read.shared"],
)
test_graphql_selection.case(
    "filter-does-not-enable-mutations",
    GraphQLFilter(include=(GraphQLOperationSelector(field="shared"),)),
    allow_mutations=False,
    expected_names=["Read.shared"],
)


@cases(mark="medium")
async def test_graphql_empty_selection_rejected(
    operation_filter: GraphQLFilter,
) -> None:
    """A filter that selects nothing fails before a test body can execute."""
    directory = temporary_directory()
    schema_path = await _write_schema(directory)

    with assert_raises(BadRequestError) as raised:
        _ = await asyncio.to_thread(
            test_graphql,
            schema_path,
            url="http://127.0.0.1:1/graphql",
            operations=operation_filter,
        )

    assert_in("selected no root fields", str(raised.exception))
    assert_in("allow_mutations", str(raised.exception))


test_graphql_empty_selection_rejected.case(
    "mutation-needs-opt-in",
    GraphQLFilter(include=(GraphQLOperationSelector(kind="mutation"),)),
)
test_graphql_empty_selection_rejected.case(
    "unknown-field", GraphQLFilter(include=(GraphQLOperationSelector(field="missing"),))
)
test_graphql_empty_selection_rejected.case(
    "case-sensitive", GraphQLFilter(include=(GraphQLOperationSelector(field="Health"),))
)
test_graphql_empty_selection_rejected.case(
    "exclude-all", GraphQLFilter(exclude=(GraphQLOperationSelector(kind="query"),))
)


@test(mark="fast")
def test_graphql_selector_requires_criterion() -> None:
    """An empty selector is probably a configuration mistake."""
    with assert_raises(BadRequestError):
        _ = GraphQLOperationSelector()


@cases(mark="fast")
def test_graphql_selector_rejects_invalid_field(field: str) -> None:
    """Fields are exact GraphQL names, not labels, patterns, or dotted paths."""
    with assert_raises(BadRequestError):
        _ = GraphQLOperationSelector(field=field)


for _index, _field in enumerate(("", " user", "Query.user", "user*", "1user", "usér")):
    test_graphql_selector_rejects_invalid_field.case(str(_index), _field)


@test(mark="fast")
def test_graphql_selector_rejects_subscription() -> None:
    """Unsupported operation kinds fail instead of disappearing from collection."""
    with assert_raises(BadRequestError):
        _ = GraphQLOperationSelector(kind="subscription")  # ty: ignore[invalid-argument-type]


@test(mark="fast")
def test_graphql_mutation_opt_in_rejects_truthy_strings() -> None:
    """A string configuration value cannot accidentally enable destructive requests."""
    with assert_raises(BadRequestError) as raised:
        _ = test_graphql(
            "unused.graphql",
            url="http://127.0.0.1:1/graphql",
            allow_mutations="false",  # ty: ignore[invalid-argument-type]
        )

    assert_in("allow_mutations must be a bool", str(raised.exception))


@cases(mark="medium")
async def test_graphql_introspection_collection(suffix: str, *, wrapped: bool) -> None:
    """Saved introspection preserves custom roots, filters, and mutation opt-in."""
    directory = temporary_directory()
    sdl_path = await _write_schema(directory)
    sdl = await asyncio.to_thread(sdl_path.read_text)
    introspection = introspection_from_schema(build_schema(sdl))
    document = (
        {"data": introspection, "extensions": {"exporter": "test"}}
        if wrapped
        else introspection
    )
    schema_path = directory / f"introspection{suffix}"
    _ = await asyncio.to_thread(
        schema_path.write_text, "\ufeff" + dumps(document), encoding="utf-8"
    )

    decorate = await asyncio.to_thread(
        test_graphql,
        schema_path,
        url="http://127.0.0.1:1/graphql",
        allow_mutations=True,
        operations=GraphQLFilter(include=(GraphQLOperationSelector(field="shared"),)),
    )

    @decorate
    async def contract() -> None:
        """No network access during collection."""

    assert_eq(list(get_test_function_params(contract)), ["Read.shared", "Write.shared"])


for _wrapper_id, _wrapped in (("raw", False), ("wrapped", True)):
    for _suffix_id, _suffix in (
        ("json", ".json"),
        ("graphql", ".graphql"),
        ("no-suffix", ""),
    ):
        test_graphql_introspection_collection.case(
            f"{_wrapper_id}-{_suffix_id}", _suffix, wrapped=_wrapped
        )


@cases(mark="medium")
async def test_graphql_invalid_introspection_rejected(document: str) -> None:
    """Malformed exports fail locally without echoing potentially sensitive content."""
    directory = temporary_directory()
    schema_path = directory / "introspection.json"
    _ = await asyncio.to_thread(schema_path.write_text, document)

    with assert_raises(BadRequestError) as raised:
        _ = await asyncio.to_thread(
            test_graphql, schema_path, url="http://127.0.0.1:1/graphql"
        )

    assert_in(str(schema_path), str(raised.exception))
    assert_not_in("export-secret", str(raised.exception))


test_graphql_invalid_introspection_rejected.case("invalid-json", "{broken")
test_graphql_invalid_introspection_rejected.case("array", "[]")
test_graphql_invalid_introspection_rejected.case("null", "null")
test_graphql_invalid_introspection_rejected.case("null-data", '{"data": null}')
test_graphql_invalid_introspection_rejected.case("missing-schema", '{"data": {}}')
test_graphql_invalid_introspection_rejected.case("invalid-schema", '{"__schema": []}')
test_graphql_invalid_introspection_rejected.case(
    "error-response", '{"errors": [{"message": "export-secret"}]}'
)
test_graphql_invalid_introspection_rejected.case(
    "partial-data",
    '{"data": {"__schema": {}}, "errors": [{"message": "export-secret"}]}',
)


@test(mark="medium")
async def test_graphql_introspection_errors_reject_valid_data() -> None:
    """A usable schema must not hide errors in its saved introspection response."""
    directory = temporary_directory()
    schema_path = directory / "partial-introspection.json"
    introspection = introspection_from_schema(
        build_schema("type Query { hello: String }")
    )
    _ = await asyncio.to_thread(
        schema_path.write_text,
        dumps({"data": introspection, "errors": [{"message": "export-secret"}]}),
    )

    with assert_raises(BadRequestError) as raised:
        _ = await asyncio.to_thread(
            test_graphql, schema_path, url="http://127.0.0.1:1/graphql"
        )

    assert_in("introspection errors", str(raised.exception))
    assert_not_in("export-secret", str(raised.exception))

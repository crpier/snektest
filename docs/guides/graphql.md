# GraphQL contracts

Install `snektest[schema]` and pass local SDL or introspection JSON to
`@test_graphql`. It collects one case per query root field, such as
`test_graphql_contract[Query.greeting]`. Collection does not contact the endpoint.
Use a disposable service: even queries can have application-specific side effects.

For introspection, pass the saved JSON path instead of the SDL path, for example
`test_graphql("introspection.json", url="http://127.0.0.1:8000/graphql")`.
Both raw `{"__schema": ...}` exports and full `{"data": {"__schema": ...}}`
responses are accepted, including UTF-8 files with a BOM. JSON is recognized by
content; a `.json` suffix requires valid JSON. Responses containing non-empty
`errors` are rejected even when they also contain schema data. Export a successful
introspection response first; Snektest does not perform live introspection.

<!-- snektest-doc: skip-run -->
```python
from hypothesis import settings

from snektest import test_graphql


@settings(max_examples=50, deadline=None)
@test_graphql(
    "schema.graphql",
    url="http://127.0.0.1:8000/graphql",
    request_timeout=5.0,
    mark="slow",
)
async def test_graphql_contract() -> None: ...
```

The body is metadata-only and is not called. `url` is the complete HTTP endpoint,
including its path. Supply a URL string and optional header dictionary, or pass
zero-argument sync or async providers. Pass fixture functions without calling
them. Snektest resolves `url` then `headers` once per case on the test loop,
before generation starts. Pass a native Schemathesis auth provider class through
`auth=` for cached login or token refresh. `checks=` accepts native Schemathesis
checks in addition to the built-in checks; raise `AssertionError` for a contract
violation. Returning `False` does not fail a check. Other check exceptions
remain errors. Auth providers and checks run
in the Hypothesis worker thread, so resolve async resources through fixtures first.
Hypothesis generates positive operations and shrinks failures. HTTP server errors,
malformed JSON, and non-object responses fail. GraphQL `errors` may be absent,
null, or an empty list. A non-empty list or any other value fails, even with
HTTP 200, partial data, or malformed error details. Transport and configuration
exceptions remain errors. Failure messages include the root field, HTTP server-error status when applicable,
and generated query. Generated values and server error messages may contain sensitive data;
review diagnostics before sharing them.

Queries are selected by default. Mutations require `allow_mutations=True`,
which permits both kinds before filtering. A mutation filter alone never enables
writes. Generated mutations may delete or modify data, and Hypothesis can repeat
requests while shrinking a failure.

Pass `operations=GraphQLFilter(...)` to select exact root fields and kinds.
Each `GraphQLOperationSelector` combines `kind` and `field` with AND; the include
and exclude tuples are OR sets, and excludes win. An empty include tuple means
all eligible fields. Names are case-sensitive GraphQL field names, not dotted
labels or patterns. Kinds refer to query/mutation semantics even with custom
root type names. Selection preserves schema order and rejects empty results.

For example, opt into one mutation explicitly:

<!-- snektest-doc: skip-run -->
```python
from snektest import GraphQLFilter, GraphQLOperationSelector, test_graphql


@test_graphql(
    "schema.graphql",
    url="http://127.0.0.1:8000/graphql",
    allow_mutations=True,
    operations=GraphQLFilter(
        include=(GraphQLOperationSelector(kind="mutation", field="createWidget"),),
    ),
    mark="slow",
)
async def test_create_widget_contract() -> None: ...
```

With a default root type, this collects
`test_create_widget_contract[Mutation.createWidget]`, independently selectable
on the CLI. Subscriptions and stateful sequences remain unsupported. A pass
does not guarantee a 2xx status, the presence of `data`, or field types matching
the SDL. Use explicit checks or ordinary tests for those requirements.
Local and worker execution use the existing console, JSON, and JUnit reporters.

Print `snektest --example graphql` for the bundled contract test.

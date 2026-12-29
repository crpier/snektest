# Start testing with Snektest

Use GIL-enabled CPython 3.15. In a uv project, install Snektest and print a
working test module into a **new** file:

```sh
uv add --dev snektest
uv run snektest --example basic > test_basic.py
uv run snektest --collect-only test_basic.py
uv run snektest test_basic.py
```

Collection lists the tests without running their bodies. Run a single test
by copying one of the printed selectors after `uv run snektest`. The guides
use `snektest` for brevity; prefix it with `uv run` in a uv project.

## Choose a guide

- **Write a test:** [named cases](cases.md#parameterized-tests), [fixtures](fixtures.md#fixtures),
  [async tests](async.md#async-support), [assertions](assert.md#rich-assertions) and [logs](logging.md#explicit-log-capture).
- **Run a suite:** [commands and filters](running.md#running-tests), [markers](markers.md#marking-tests),
  [workers and deadlines](workers.md#execution-model), [reports](reports.md#collection-and-reports)
  and [rerunning failures](running.md#rerun-the-last-cli-failures).
- **Check a contract:** [typing](typing.md#python-native-type-contracts),
  [Hypothesis](properties.md#property-based-testing-with-hypothesis), [OpenAPI](openapi.md#openapi-contract-testing)
  or [GraphQL](graphql.md#graphql-contracts).
- **Measure a budget:** [timing](performance.md#performance-benchmarks) or [memory](assertions.md#memory-assertions).
- **Integrate Snektest:** [Python runner](embedding.md#embedding-snektest),
  [authoring guide and agent skill](agents.md#built-in-authoring-guide)
  or [assertion helpers](assertions.md#assertions-reference).

## Beyond the first test

Use a [fixture](fixtures.md#fixtures) to give a test fresh resources. This example checks
that a rejected reservation leaves enough stock for a valid retry:

```python
from collections.abc import AsyncGenerator

from snektest import assert_raises, fixture, test


def reserve(stock: dict[str, int], sku: str, quantity: int) -> None:
    if not 0 < quantity <= stock[sku]:
        raise ValueError("invalid reservation quantity")
    stock[sku] -= quantity


@fixture
async def inventory() -> AsyncGenerator[dict[str, int]]:
    yield {"notebook": 3}


@test
async def test_rejected_reservation_leaves_stock_available() -> None:
    stock = await inventory()

    with assert_raises(ValueError, match="invalid reservation quantity"):
        reserve(stock, "notebook", 4)

    assert stock["notebook"] == 3
    reserve(stock, "notebook", 3)
    assert stock["notebook"] == 0
```

Use `@test` when no configuration is needed (`@test()` also works).
Use `@test(mark=...)` to [label the resources a test may use](markers.md#marking-tests).
Assert results instead of returning them: `@test` and `@cases` must finish with
`None`. Snektest awaits a native coroutine returned by the test callable once;
any remaining non-`None` value is a `TypeError` (`ERROR`). It does not iterate
returned generators.

### Testing philosophy

Test observable behavior at the smallest boundary that proves the requirement.
Keep expectations in the test or its named case row. Use fixtures to own
resources and cleanup, not to hide what passes. A rejection test should check
required state and recovery as well as the error, as the reservation example
does. See the [testing philosophy](https://github.com/crpier/snektest/blob/main/docs/testing-philosophy.md)
for examples, tradeoffs, and what Snektest enforces versus what authors decide.
For the installed summary, run `snektest --agent-docs philosophy`.
The [integration cookbook](https://github.com/crpier/snektest/blob/main/docs/integration/README.md) applies these ideas to
loopback HTTP, SQLite rollback, file arrivals and overlapping background jobs.
Each recipe includes a defect you can introduce to check what the test proves.

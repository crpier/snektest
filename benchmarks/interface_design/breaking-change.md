# Breaking change: tests, cases and fixtures

**Design record, not a release plan.** “Today” below means the pre-redesign
interface used in the experiments. See [current usage](../../README.md) for
what the checked-out package supports. The design below is not a guarantee
that this revision provides the new API.

**The rule:** register data when the module loads, acquire resources when
the test runs. A test parameter is always supplied by its declaration,
never by matching its name to a fixture. Call a fixture to borrow a resource
now. Pass a function when an integration needs a value later. Use a Python
context manager when you own cleanup.

## Writing tests

A payment provider can deliver the same webhook twice. Our inbox uses the
provider and event ID as a key. Provider names ignore case and surrounding
spaces; event IDs are opaque. The first accepted payload wins.

We'll start with the key, then test duplicate delivery, then put two writers
on the same database. The small [application module](#the-application-under-test)
is included below. The database examples use `aiosqlite`.

### One behavior, one function

**`tests/test_keys.py`**

```python
lazy from inbox import event_key
lazy from snektest import test


@test
def test_event_ids_keep_their_case() -> None:
    assert event_key(" Billing ", "Evt_A") == ("billing", "Evt_A")
```

A plain test takes no arguments. Use `@test` for both `def` and `async def`.
Use `@test(mark="fast")` when you want to select it by resource group.
The function name is its rerun name. Write ordinary Python comparisons,
observed value on the left. A failed equality shows the expression and
the difference. Use `assert x is not None` to narrow `x` in place. Use
`assert flag is True` when truthiness alone isn't enough.

### Give each example a name

A retry might change the spelling of the provider, the event ID, or both.
These inputs belong together. Give the test a signature and register calls
against it.

**`tests/test_delivery.py`**

```python
lazy from inbox import payloads, record
lazy from snektest import cases, temporary_directory

lazy from .resources import connection


@cases
async def test_delivery(provider: str, event_id: str, *, accepted: bool) -> None:
    db = await connection(temporary_directory() / "inbox.db")
    first = await record(db, "billing", "Evt_A", "original")
    assert first is True

    inserted = await record(db, provider, event_id, "second")
    assert inserted is accepted
    expected = ["original", "second"] if accepted else ["original"]
    assert await payloads(db) == expected, "stored deliveries"


test_delivery.case("retry", " BILLING ", "Evt_A", accepted=False)
test_delivery.case("different-id", "billing", "evt_a", accepted=True)
test_delivery.case("different-provider", "shipping", "Evt_A", accepted=True)
```

The first argument to `.case()` is the case ID. Everything after it must
match the test signature, including keyword-only arguments and defaults.
An editor can flag a missing `accepted=` or a string in its place at the
registration line. No tuple unpacking, parameter-name strings or special
argument order.

Put the calls directly below the function. Name flags at the call site:
`accepted=False` tells a reader more than a trailing `False`. When several
tests share an ID like `retry`, search for `test_delivery.case` to see only
that test's registrations.

Each row gets a separate result and a fresh function lifetime. A failure
in `retry` doesn't require running the other rows to recreate its setup.
Use the same selector to collect, run or debug it:

```sh
uv run snektest --collect-only tests/test_delivery.py
uv run snektest 'tests/test_delivery.py::test_delivery[retry]'
```

Register **data** at module scope. Acquire **resources** inside the body.
For independent choices, generate registrations with a loop rather than
looping over inputs inside the test. For example, replace the single
`retry` registration above with this grid of equivalent spellings:

```python
lazy from itertools import product

spellings = {"lower": "billing", "upper": "BILLING"}
padding = {"trimmed": "", "padded": " "}

for (style, name), (spacing, pad) in product(spellings.items(), padding.items()):
    test_delivery.case(
        f"{style}-{spacing}", f"{pad}{name}{pad}", "Evt_A", accepted=False
    )
```

Now `upper-padded` can be rerun on its own. Use stable IDs, not the
representation of a value. A loop **inside** a test is still appropriate
when each step depends on the state left by the previous one.

Use `@cases(mark="medium")` to select the whole table by resource group.
The mark belongs to the declaration, not to the loop or an individual row.

### Share setup by importing a function

Make `tests/` a package with an empty `__init__.py`. The resource module
is ordinary Python; it has no special filename or automatic discovery.

**`tests/resources.py`**

```python
lazy from collections.abc import AsyncGenerator
lazy from pathlib import Path

lazy import aiosqlite
lazy from inbox import initialize
lazy from snektest import fixture


@fixture
async def connection(path: Path) -> AsyncGenerator[aiosqlite.Connection]:
    async with aiosqlite.connect(path, timeout=0) as db:
        await initialize(db)
        yield db
```

The author writes a generator. The caller gets the yielded value:
`await connection(path)` has type `aiosqlite.Connection`. A synchronous
fixture yielding `T` is called as `resource(...)` and returns `T`.
Use ordinary arguments, imports and editor navigation. A fixture calls
another fixture in exactly the same way a test does.

By default, **each call creates a resource**. Keep the result in a local
variable to reuse it. Snektest closes resources in reverse setup order,
including after a failed assertion. Don't close a borrowed resource or put
the fixture call in another `async with`. If a resource must end halfway
through a test, instead write a normal Python context manager and own it
at the call site.

### Two connections, one failure and a retry

**`tests/test_contention.py`**

```python
lazy from sqlite3 import SQLITE_BUSY, OperationalError

lazy from inbox import payloads, record
lazy from snektest import assert_raises, temporary_directory, test

lazy from .resources import connection


@test(mark="medium")
async def test_retry_after_writer_contention() -> None:
    path = temporary_directory(retention="on-failure") / "inbox.db"
    writer = await connection(path)
    retrying = await connection(path)

    first = await record(writer, "billing", "A", "first")
    assert first is True
    with assert_raises(OperationalError) as busy:
        await record(retrying, "billing", "B", "second")
    assert busy.exception.sqlite_errorcode == SQLITE_BUSY
    await retrying.rollback()

    await writer.commit()
    second = await record(retrying, "billing", "B", "second")
    assert second is True
    await retrying.commit()

    observer = await connection(path)
    assert await payloads(observer) == ["first", "second"]
```

The first uncommitted write holds SQLite's write lock. The zero busy
timeout makes the second write fail immediately; there is no scheduling
guess or sleep. Checking the SQLite code rules out an unrelated operational
error. Reading through a third connection proves both writes were committed
and the retry preserved the original row.

The path is shared because the test passes it three times. The connections
are independent because it calls the fixture three times. The runner closes
the observer, retrying connection and writer before deciding whether to
remove the directory. The test owns transaction decisions; the fixture
owns connection lifetime.

### When a script needs the same setup

If an inbox maintenance script also needs an initialized database, move
the reusable part of `tests/resources.py` into an ordinary context manager.
The fixture is now a small adapter. The tests don't change.

```python
lazy from collections.abc import AsyncGenerator
lazy from contextlib import asynccontextmanager
lazy from pathlib import Path

lazy import aiosqlite
lazy from inbox import initialize
lazy from snektest import fixture


@asynccontextmanager
async def open_connection(path: Path) -> AsyncGenerator[aiosqlite.Connection]:
    async with aiosqlite.connect(path, timeout=0) as db:
        await initialize(db)
        yield db


@fixture
async def connection(path: Path) -> AsyncGenerator[aiosqlite.Connection]:
    async with open_connection(path) as db:
        yield db
```

The script uses `async with open_connection(path) as db:`. Its block owns
the connection; there's no runner, session cache or fixture dependency graph.
Pass dependencies explicitly. Use the same pattern inside a test for a
shorter lifetime. If a transaction must roll back on a body exception,
put its transaction block **around the work**, not around a fixture's
`yield`. A test failure isn't thrown back into the fixture generator.

### When an integration needs a value later

Suppose the inbox exposes an HTTP service. A test can write
`url = await server()`, but a schema decorator runs while the module is
imported. Pass the function itself. For a fixture with arguments, pass a
zero-argument function that makes the call.

```python
lazy from snektest import test_schema

lazy from .resources import credentials, server


def billing_headers() -> dict[str, str]:
    return credentials(account="billing")


@test_schema("api.json", base_url=server, headers=billing_headers)
async def test_inbox_api() -> None: ...
```

The integration calls `server` and awaits its result, then calls
`billing_headers`, once per selected operation before generating requests.
A helper can also be asynchronous. Collection alone starts nothing. A
session-scoped server is shared within a process; function-scoped credentials
are fresh for each operation. Only integration arguments that document this
behavior call functions for you. A function passed to `.case()` is still data.

### When a test fails

A failing named case should point to **two places**: the assertion that
failed and the `.case()` call that supplied its inputs. Show a copyable
rerun command with the full selector. The registration line is a navigation
hint, not an identity: every iteration of a loop can share it. Don't print
arbitrary input representations to reconstruct the call.

In the retry case, a
broken implementation might correctly return `False` but replace the old
payload. The final assertion distinguishes that bug from accepting a
duplicate. The useful diagnostic is the first differing list element,
not the internals of the case registration wrapper.

Keep setup, body and teardown failures distinct. A bad registration should
point at the `.case(...)` call during collection, before any database
opens. A failed connection close shouldn't erase a body assertion.
Use `--json-output` for structured details and `--pdb` for a local
post-mortem. No new reporter or output format is proposed.

### The application under test

<details>
<summary>Show the SQLite inbox used in all three tests</summary>

**`inbox.py`**, alongside `tests/`. This is application code, not a
Snektest utility. The caller decides when to commit or roll back.

```python
lazy from aiosqlite import Connection


def event_key(provider: str, event_id: str) -> tuple[str, str]:
    return provider.strip().casefold(), event_id


async def initialize(db: Connection) -> None:
    async with db.execute(
        "CREATE TABLE IF NOT EXISTS inbox ("
        "provider TEXT NOT NULL, event_id TEXT NOT NULL, payload TEXT NOT NULL, "
        "UNIQUE(provider, event_id))"
    ):
        pass
    await db.commit()


async def record(db: Connection, provider: str, event_id: str, payload: str) -> bool:
    async with db.execute(
        "INSERT INTO inbox VALUES (?, ?, ?) ON CONFLICT(provider, event_id) DO NOTHING",
        (*event_key(provider, event_id), payload),
    ) as cursor:
        return cursor.rowcount == 1


async def payloads(db: Connection) -> list[str]:
    async with db.execute("SELECT payload FROM inbox ORDER BY rowid") as cursor:
        return [str(row[0]) for row in await cursor.fetchall()]
```

</details>

---

## Design notes for reviewers

The guide above is the proposed everyday interface. The rest describes
the decisions that make it work and where it breaks existing code.

### What changes

| Today | Draft | Reason |
|---|---|---|
| `@test()` required | Prefer `@test`; keep `@test()` valid | An unconfigured test doesn't need a decorator factory. |
| `@test([Param(...)], ...)` | `@cases` and one named `.case(...)` per invocation | The function signature checks every argument, including the third and later ones. |
| Several axes implicitly multiply | Explicit Python loops or `itertools.product` at registration | The author chooses rows or combinations without learning another decorator. |
| `load_fixture(db(path))` | `db(path)` | A call in a running test should give the resource. |
| `await load_fixture(client())` | `await client()` | One visible suspension point. |
| `@test_schema(..., base_url=server())` | `@test_schema(..., base_url=server)` | Pass the function, not an already acquired value or coroutine. |
| `async with connection(path) as db:` for standalone setup | `async with open_connection(path) as db:` | The context manager, not the runner, owns this lifetime. |
| A helper accepts `Fixture[T]` or `AsyncFixture[T]` and loads it | Accept a value if already acquired, or a zero-argument callable for later | The helper doesn't need to know about the registry. |

**The dangerous migration is a fixture whose value is itself a context
manager.** Old `with db() as conn:` can still be valid Python but now
enter a transaction on a borrowed connection instead of owning setup and
teardown. Audit these calls, decorator arguments, module globals and
fixture factories before changing the decorator. Don't silently choose
between value and handle by inspecting whether a runner happens to exist.

### Registration contract

- `@test` runs once and must be callable without arguments. `@cases`
  requires at least one registration. Keeping them separate makes an
  accidentally empty table an error, even under `--allow-empty`.
  Both accept the same optional `mark`, `mutex` and `xfail` configuration.
- The decorated case declaration is a registrar, not a second callable
  test interface. A positional-only ID precedes the original `ParamSpec`;
  a test parameter named `name` therefore remains usable. Bind at
  registration, preserve defaults, reject unknown or missing arguments.
  Runtime binding checks call shape, not Python annotations.
- Register in the declaring module during import. Freeze once, in
  registration order, before selection and worker manifest validation.
  Reject late additions, invalid or duplicate IDs and more than 10,000
  rows per test. Keep today's case ID restrictions and selector syntax.
  Product migrations need new single IDs; old multi-axis selectors and
  any stored benchmark identities using them must be updated.
- Parameterized inputs are data, not factories. Python still evaluates
  arguments at import time. Do not copy arbitrary objects, infer names
  from their values or implicitly resolve a fixture passed as data.

### Ownership and typing contract

- `@fixture` preserves parameters and changes the return visible to the
  caller from generator to value, or async generator to coroutine of that
  value. Use ordinary Python helpers for pure computation, not fixtures.
  The declared generator must yield once.
- Default function scope is fresh per call. `scope="session"` takes no
  arguments and caches per execution process. `scope="run"` remains a
  zero-argument module-level fixture with host-owned setup and a copied,
  serializable descriptor. Neither means one mutable object shared across
  processes. Don't promote a database connection to run scope.
- Narrower lifetimes can use longer-lived ones, never the reverse.
  Dependencies outlive their dependents. Async generator setup and teardown
  stay in the same fixture-owned task; callers receive the yielded resource,
  not that task's context. Preserve existing cancellation and cleanup rules.
- Acquisition requires an active lifetime. Report a `FixtureError` at
  the offending call otherwise. During collection suggest passing the
  function instead of calling it. Retire public `load_fixture`, `Fixture`
  and `AsyncFixture` in this design, not the internal registry machinery.
  There is no `.defer()` or automatic standalone mode.
- For OpenAPI, workflows and GraphQL, accept a literal `T` or
  `Callable[[], T | Awaitable[T]]` only for URL and headers. Here `T`
  is `str` or `dict[str, str]` respectively; headers may also be omitted.
  Resolve URL then headers on the test loop once per case, not per
  Hypothesis draw or workflow step. Await once if needed, validate before
  HTTP work, and let provider errors surface at their source. Already
  acquired fixtures still tear down. Cache by fixture definition, not
  by provider. A provider must not return a raw resource requiring cleanup.
- Standard typing can check call arguments, result types and required
  awaits where a concrete value is expected. It cannot prove a resource
  never escapes, detect every forgotten await, or infer the ambient
  fixture lifetime. The registry still rejects invalid dependencies.
  We deliberately accept that trade rather than require a context
  parameter in every test.

### Assertion contract

- Prefer Python `assert` in collected test modules. Write one observation
  per assertion when you need independent diagnostics. Use the statement's
  optional message for lazy context **in addition to** the difference.
  Keep actions that change state outside assertions. Use `assert_raises`
  for exceptions; keep the memory and benchmark contexts.
- Type-check the original source. During collection, instrument assertions
  in test modules, not application code. Preserve source positions, Python
  operators, order, short-circuiting, one evaluation per executed operand,
  and one await per awaited expression. In a chain of up to eight links, report the failed link.
  Use bounded previews and equality explanations. Do not rerun expressions,
  dump locals or promise intermediate values for arbitrary predicates.
- Only a false test assertion becomes a Snektest failure. An exception while
  evaluating the expression, including an application `AssertionError`,
  remains an error unless already a Snektest failure. Preserve XFAIL rules.
  Keep explicit helpers for reusable checks in ordinary imported modules;
  don't assume an import will be rewritten. No blanket conversion of
  `AssertionError`.
- Do not mechanically translate existing helpers. `assert_true(x)` requires
  `x is True`; `assert x` checks truthiness. `assert_eq` uses `!=` to detect
  failure, not the inverse of `==` for all Python objects. Its `msg=` replaces
  the automatic explanation. Keep those existing contracts.
- Reject optimized test runs before test imports rather than risk silently
  skipped assertions outside the compiler's coverage. This applies even to helper-only suites.

### What stays out

Keep the explicit assertion functions, dynamic outcomes, markers, CLI,
worker model and specialized decorators. A named regression belongs in
`.case()`; a generated history belongs in `@test_hypothesis`. A property
test has one test lifetime, not a new function teardown after each draw.
Use a normal context manager inside the property for per-example cleanup.

No additional axes language, automatic fixture injection, state-machine
decorators, observation helpers or scheduling primitives in this draft.
The standard library already expresses the loops and resource scopes above.
The price is explicit product IDs and a little more registration code.

### Evidence and unresolved decisions

The [Direct prototype](frameworks/direct.py.txt) and its
[typing surface](frameworks/direct.pyi.txt) demonstrate bare tests, direct
fixture acquisition and typed rows. They do **not** implement this whole
proposal. In particular, the prototype re-registers the growing table
on every row, doesn't detect an empty declaration and lacks the proposed
combined decorator options and run-scope adaptation.

**Revised assertion examples:** The five SQLite cases passed strict ty,
collection and both local and two-worker execution with the experimental
chain compiler, Direct for unconfigured decorators and stock configured
`@test`. Deliberately overwriting the first payload on a duplicate failed
the isolated retry at `$[0]` with the supplied context and both strings.

**Earlier example check:** Before the assertion revision, the examples passed strict ty
and ran against SQLite with `aiosqlite` 0.22.1, importing bare `test`,
`cases` and `fixture` from Direct and everything else from Snektest.
Both the three explicit rows and the replacement grid collected and ran,
including the isolated `retry` and `upper-padded` selectors. This checks
the examples, not availability of the proposed top-level imports.

**Prefer statements provisionally, not a pytest clone.** In the
[assertion study](assertions/README.md), rewriting made failures much
more informative than unmodified statements. Helpers tied the first
rewrite on diagnosis and defect detection. Python operators won the
static-check tiebreaker without rejecting valid mixed-type comparisons.
A second compiler prototype explained chained comparisons, but better
helper messages also closed the gap on most readings. Helpers caught more
of the harder exploratory faults. Keep both; the evidence doesn't warrant
deleting helpers or changing production yet.

**Keep registrations below the test.** In the [maintenance benchmark](maintenance/README.md),
the call layout completed 11/12 tasks, versus 10/12 for a positional
decorator table and 9/12 for a table of named records. Counting a mistyped
selector as a failed first attempt ties calls and the positional table;
calls win the predefined diagnosis tiebreaker. All 18 failure-driven
reruns selected the correct case first. The difference came from finding
a case by inputs: two positional-table maintainers ran the wrong row.
These are small, model-based results for complete layouts, not proof
that vertical placement alone helps. Keep stable selectors; don't add
a line-number selector to this draft.

**No fixture-specific deferral.** The [ownership and provider probes](deferral/README.md)
exercise real HTTP requests, worker lifetimes and SQLite rollback. A
provider can combine fixture results without declaring another fixture.
A handle could preserve today's integration signatures, but would still
need different rules for standalone dependency loading, scope and
exception propagation. The trade is an explicit context-manager adapter
for resources shared with scripts. Static checking also cannot tell that
a synchronous fixture call yielding a valid literal happened too early;
the collection error matters.

The [research archive](README.md)
remains evidence for these choices, not a product roadmap.

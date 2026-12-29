# Fixtures

Define fixtures as generator functions decorated with `@fixture`, annotated
`Generator[T]` or `AsyncGenerator[T]`. Yield the resource once. Call a sync
fixture to get the resource, or await an async fixture call. The runner owns
teardown.

- A **function** fixture (`@fixture`) creates a fresh resource per call, not per
  test. Pass arguments at the call site, e.g. `make_user("Ada")`.
- A **session** fixture (`@fixture(scope="session")`) takes no arguments and
  caches its resource once per execution process.
- A **run** fixture (`@fixture(scope="run")`) is a zero-argument, module-level
  fixture set up lazily once by the command. Yield an inert stdlib-pickle
  descriptor of at most 1 MiB. Each worker receives an independent decoded
  copy, not a shared live resource such as a database connection.

`scope=` also accepts the corresponding `Scope` enum members. For
parameter-dependent setup, use a function fixture or have a cached fixture
return a factory. Session and run fixtures must declare no parameters, even
optional ones. Static typing checks that you can call the fixture without
arguments; a function with defaults can still pass that check. Snektest checks
the stricter declaration rule without evaluating annotations (at decoration
for run fixtures, on load for session fixtures).

```python
from collections.abc import AsyncGenerator

from snektest import fixture, test


@fixture(scope="session")
async def connection_pool() -> AsyncGenerator[dict[str, str]]:
    # One setup per execution process that calls the fixture.
    pool = {"host": "localhost", "status": "connected"}
    yield pool
    pool["status"] = "disconnected"


@test(mark="fast")
async def test_connection() -> None:
    pool = await connection_pool()
    assert pool["status"] == "connected"
```

Call fixtures in a running test or another fixture with an active lifetime.
Acquisition outside that lifetime raises `FixtureError`. For standalone setup,
use `contextlib.contextmanager` or `asynccontextmanager` to define a context
manager you can use both around the fixture's `yield` and in a script. A fixture
call does not manage a standalone lifetime. If the returned resource is itself
a context manager, `with resource()` enters that resource (for example, a
database transaction), not the fixture's setup and teardown.

## Fixtures depending on fixtures

A fixture can depend on another by calling it in its own body. The rules:

- A **function** fixture may depend on a function, session, or run fixture.
- A **session** fixture may depend on another session or run fixture.
- A **run** fixture may depend on another run fixture.
- A **session** fixture may **not** depend on a function fixture: the session
  fixture is cached for that process's session and would outlive the per-test
  dependency, so snektest raises `FixtureError`.
- A function fixture depending on a session fixture reuses the cached session
  instance, exactly like a test would.
- An **async** fixture may depend on a sync or async fixture (await the async
  ones). A **sync** fixture can only depend on sync fixtures, since its body
  cannot await an async dependency. A cycle among concurrent async session or
  run setups raises `FixtureError` instead of leaving tasks waiting on each other.
- **Teardown is depending-fixture-first**: a fixture is torn down before the
  fixtures it loaded, so it may safely use them during its own teardown. This
  holds across function, session, and run scope.

If function or session setup raises, look for a `Fixture setup:` note alongside
the original traceback. It lists the available dependency path by fixture name
and scope, without argument or resource values. Snektest adds the note to the
report, not the exception itself. These path notes do not cover cancellation
or teardown. See [Execution Model](workers.md#execution-model) for run fixture publication
diagnostics.

```python
from collections.abc import Generator

from snektest import assert_eq, fixture, test


@fixture(scope="session")
def base_config() -> Generator[dict[str, str]]:
    yield {"region": "us-east-1"}


@fixture
def client() -> Generator[dict[str, str]]:
    # Function fixture reusing the cached session fixture above.
    config = base_config()
    yield {"region": config["region"], "session": "open"}


@fixture
def request_scope() -> Generator[dict[str, str]]:
    conn = client()
    yield dict(conn)
    # `client` is still alive here: a depending fixture tears down before its
    # dependency, so teardown may use it.
    assert_eq(conn["session"], "open")


@test(mark="fast")
def test_layered_fixtures() -> None:
    scope = request_scope()
    assert_eq(scope["region"], "us-east-1")
```

A session fixture that tries to load a function fixture is rejected:

<!-- snektest-doc: expect-fail -->
```python
from collections.abc import Generator

from snektest import fixture, test


@fixture
def temp_file() -> Generator[str]:
    yield "/tmp/scratch"


@fixture(scope="session")
def cache() -> Generator[dict[str, str]]:
    # FixtureError: a session fixture cannot depend on a function fixture.
    path = temp_file()
    yield {"path": path}


@test(mark="fast")
def test_session_cannot_use_function_fixture() -> None:
    _ = cache()
```

Prefer acquiring fixtures before actions and assertions so setup is not hidden
behind an earlier failure or branch.

## SQLite fixtures and transactions

```bash
snektest --example transactions > test_transactions.py
snektest test_transactions.py
```

The example uses stdlib SQLite and a disposable database for each test:

- **Bind once to share.** Two calls with the same arguments still open two
  connections; one cannot see the other's uncommitted writes. Load the owning
  fixture first and pass its connection to borrowers, so their teardown runs
  before it closes. Passing a value alone does not establish a dependency.
- **Protect partial setup.** Enter an ordinary context manager or start the
  `try/finally` as soon as the resource is acquired, before setup that might
  raise and before `yield`.
- **Choose where rollback happens.** Roll back unconditionally in fixtures for
  isolation. Errors in the test or a dependent fixture aren't thrown into
  `yield`, so a commit-on-normal-exit context can commit. Put the transaction
  around the work in the test, and catch expected exceptions outside it.

Use `snektest --example fixtures` for the basic fixture call shapes.

## Managed temporary directories

`temporary_directory(*, base=None, retention="never") -> Path` is a sync fixture
that you can call directly in sync or async tests and fixture setup. Each call returns a
unique private absolute path; ordinary resource teardown and test-task/background
classification finish before directory policy runs.

```python
from snektest import assert_eq, temporary_directory, test


@test(mark="medium")
def test_owned_file() -> None:
    root = temporary_directory(retention="on-failure")
    target = root / "payload.txt"
    _ = target.write_text("payload", encoding="utf-8")
    assert_eq(target.read_text(encoding="utf-8"), "payload")
```

Default `"never"` attempts cleanup even on failure. `"on-failure"` retains FAIL,
ERROR, XPASS, setup/teardown and background failures, but not consumed exceptions
or SKIP/XFAIL. `"always"` keeps successful artifacts too. Completed console runs
report paths only; JSON schema version 1 adds optional `retained_directories`
arrays on individual tests and the run aggregate. Cleanup errors remain fixture
errors alongside the original test failure; no artifact contents are attached.

Use `base=` with an **existing**, short, private directory to avoid a small tmpfs
or long socket paths. Pass the allocated path explicitly to dependencies/children;
Snektest never changes global `TMPDIR`, sweeps unrelated data, or stops processes.
Stop/reap consumers before deletion. Roots allocated during session-fixture setup
survive that process's session teardown; session retain-on-failure considers any
failure observed by that process, not other workers or later run-fixture errors.
Run-fixture and standalone context-manager ownership are unsupported. Console
reports list retained paths after failure details, grouped by the test that
retained them when it has multiple paths.

Recursive removal runs off the shared event loop and waits through caller
cancellation. Filesystem threads cannot be interrupted, so a stalled removal can
exceed `--timeout` and still needs an outer process/CI deadline. Crashes/SIGKILL
can orphan roots, and interrupted runs may lack a completed path report. Retained
or orphaned roots require deliberate owner-checked cleanup; there is no automatic
historical pruning. Print `snektest --example temporary` and read
[temporary-directory policy](https://github.com/crpier/snektest/blob/main/docs/temporary-directories.md) for ordering and limits.

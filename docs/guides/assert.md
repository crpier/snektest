# Rich Assertions

Use Python `assert` for ordinary checks in `test_*.py`. Put the observed
value on the left of `==`. Add a message after a comma for context; it's
evaluated only on failure and does **not** replace the comparison.

<!-- snektest-doc: expect-fail -->
```python
from snektest import test


@test(mark="fast")
def test_delivery() -> None:
    stored = {"ids": [5, 37]}
    assert stored == {"ids": [5, 63]}, "stored deliveries"
```

```text
E       stored deliveries
E       assert stored == {"ids": [5, 63]}
E       {'ids': [5, 37]} != {'ids': [5, 63]}
E       Differing keys: ['ids']
E       First differing index at $['ids']: 1
E       At $['ids'][1]: 37 != 63
```

Write `assert item is not None` or `assert isinstance(item, str)` to
narrow the existing variable. Use `assert flag is True` for an exact
boolean; `assert flag` tests truthiness. A chain like
`assert 0 < await usage() < limit` evaluates the middle expression once
and short-circuits. A top-level `and` points to the first false immediate
clause, with operand details if it is a comparison. The combined limit is eight
checks, counting each comparison link separately. Longer chains and conjunctions,
and predicates such as top-level `or` and `not`, show only the expression. Split
complex checks into separate assertions when each can stand on its own; keep any
short-circuit guards that protect later expressions. Use `assert await check()`:
rewritten direct truth checks such as `assert check()` raise `TypeError` if the
value is a native coroutine. This also applies to eligible immediate `and`
clauses, not to comparisons, nested `or`/`not`, or arbitrary awaitables. See
[assertion behavior and limits](https://github.com/crpier/snektest/blob/main/docs/native-assertions.md).

A false statement in a collected test is an `AssertionFailure` and honors
`xfail=`. An application `AssertionError` or an explicit `raise AssertionError`
is still an error. Rewriting is scoped to test modules during collection;
if you see a blank `AssertionError:` under `ERROR`, open the last traceback
location. For a test expectation in an ordinary imported module, return the
observation and assert in the test, or use a Snektest helper. For an application
invariant, investigate the application. Catch
only the exceptions you expect so a broad `except Exception` does not hide a
failed assertion.
Use `assert_raises` for expected exceptions. Collection refuses optimized
Python (`-O`, `-OO`, nonzero `PYTHONOPTIMIZE`) because it can silently
remove assertions from imports. Keep setup and other actions outside checks.

**Equality diagnostics.** In collected tests, `assert actual == expected` shares
bounded failure details with `assert_eq(actual, expected)`. Each keeps its own
comparison semantics: the statement uses `==`; the helper fails on `!=`.
A nonempty helper `msg=` replaces the automatic explanation.

Exact built-in values can show nested key/index paths, the first missing or
extra item after a matching sequence prefix, and missing or extra set members
(small primitives or one level of `frozenset` bundles). Short hashes help
distinguish clipped key paths and bundles. Multiline strings can show
expected-to-actual diffs even inside containers, including moved line breaks
and added blank lines. Trailing whitespace and changed line endings are visible.
Long strings and bytes use separate zero-based character and byte offsets.

Diagnostics don't call custom hooks or inspect object fields, but a mapping can
still show differences at safe sibling keys. For precise dataclass diagnostics,
compare the fields your test cares about directly (for example,
`assert actual.total == expected.total`), rather than using `asdict`. Such
checks cover only the fields you name. Console and JSON share the explanation;
bounded previews are not redacted. See
[diagnostic limits and safety](https://github.com/crpier/snektest/blob/main/docs/equality-diagnostics.md).

For example:

<!-- snektest-doc: expect-fail -->
```python
from snektest import assert_eq, test


@test(mark="fast")
def test_show_dict_diff() -> None:
    assert_eq({"name": "alice", "age": 30}, {"name": "bob", "age": 30})
```

```text
E       {'name': 'alice', 'age': 30} != {'name': 'bob', 'age': 30}
E       Differing keys: ['name']
E       At $['name']: 'alice' != 'bob'
```

<!-- snektest-doc: expect-fail -->
```python
from snektest import assert_in, test


@test(mark="fast")
def test_show_in_assertion() -> None:
    assert_in("qux", ["foo", "bar", "baz"])
```

```text
E       'qux' not found in ['foo', 'bar', 'baz']
```

## Skips and known defects

Call `skip(reason)` when the current environment cannot run a test. Call
`xfail(reason)` when the test reaches a known defect dynamically. Every reason
must be a non-empty, already-trimmed string.

Use `xfail=` on `@test` when the whole test tracks a known assertion defect. A
Snektest assertion failure then reports XFAIL. If the assertion starts passing,
the test reports XPASS and the command exits with status 1 until you remove the
stale declaration. Unexpected exceptions remain errors rather than being hidden
as expected failures.

The same rule applies to concurrent work. If an `asyncio.TaskGroup` raises
an `ExceptionGroup` containing only Snektest assertion failures, the test
reports one failure (or XFAIL). A nested group containing even one unexpected
exception, including an application `AssertionError`, reports an error.

```python
import os

from snektest import assert_eq, skip, test


@test(mark="fast")
def test_optional_payment_service() -> None:
    if os.environ.get("PAYMENTS_URL") is None:
        skip("PAYMENTS_URL is not configured")


@test(mark="fast", xfail="comparison normalization is not fixed yet")
def test_known_comparison_defect() -> None:
    assert_eq("snektest", "SNEKTEST")
```

SKIP and XFAIL do not fail the command. XPASS is strict and does. Function
fixtures established before a dynamic outcome still tear down; any teardown
failure is reported and makes the command fail. Console output, JSON and the
[`RunResult` returned by `run()`](embedding.md#embedding-snektest) retain each state and reason.

| Test outcome | JSON status | Summary count | Exit status by itself |
| --- | --- | --- | --- |
| Pass | `passed` | `passed` | 0 |
| Skip | `skipped` | `skipped` | 0 |
| Expected failure | `expected_failure` | `expected_failures` | 0 |
| Unexpected pass | `unexpected_pass` | `unexpected_passes` | 1 |
| Assertion failure | `failed` | `failed` | 1 |
| Unexpected exception | `error` | `errors` | 1 |

Fixture teardown does not replace the test outcome. Function teardown increments
`fixture_teardown_failed` once for each failed teardown, with every record in the
test's `fixture_teardown_failures`. Session and run teardown failures have
separate counts. Any teardown failure makes the command exit 1. Console progress
flags function teardown failures and distinguishes a passed body from a clean
pass. Mixed runs exit 1 if any row or teardown condition says 1.

## Public Errors

Catch user-facing framework failures with `SnektestError`. Its exported
subclasses are `AssertionFailure`, `BadRequestError`, `CollectionError`,
`FixtureError`, `SchemaGenerationError`, and `TestTimeoutError`. All are also
ordinary `Exception` subclasses. `AssertionFailure` remains an `AssertionError`.
Internal invariant failures are not exported from the top-level package.

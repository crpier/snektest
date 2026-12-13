# Native test assertions

Use `assert actual == expected, "context"` in a `test_*.py` function. The
optional message is evaluated on failure only and accompanies the difference.
Use `assert item is not None` or `assert isinstance(item, str)` to narrow the
original variable. `assert flag` checks truthiness; `assert flag is True`
requires the boolean singleton. Use `assert_raises` for exceptions and keep
actions such as writes outside assertions.

## What gets compiled

Snektest compiles the original Python source during collection. Editors and
type checkers see the unmodified file. Only function bodies in test modules
are instrumented, including async functions and helpers defined there. Module
and class initialization retain normal Python semantics. A failing import
is still a collection error, not a test result.

`assertion_rewrite.py` supplies a source loader for direct test imports.
While the collector imports a module, a temporary finder also handles
`test_*.py` siblings loaded early via package-relative imports (including
from package initialization). It matches only the collector's synthetic
namespace and is removed even on import failure. The collector does not
reuse an uninstrumented early import for a selected test. The loader reads
source afresh and neither reads nor writes the ordinary bytecode cache for
these tests. Original file and line locations remain available to tracebacks,
coverage and the debugger. The fixture host and execution workers collect the
same way as the local runner.

This isn't a permanent import hook. Ordinary application imports, code loaded
outside collection, generated code passed to `exec`, and functions passed
directly to low-level execution without collection are not rewritten. Use
explicit helpers such as `assert_eq` for shared checks in non-test modules.
If your linter prohibits `assert`, allow it specifically for test files.

**Run without Python optimization.** `-O`, `-OO` and nonzero
`PYTHONOPTIMIZE` can erase checks in uninstrumented imports. Collection
(including `--collect-only` and programmatic collection) rejects optimized
interpreters before importing tests, even in a helper-only suite. The CLI
returns exit 2. Informational commands do not require collection.

## Evaluation and diagnostics

A false test statement raises `AssertionFailure` at the original statement.
This follows the existing failure, static XFAIL, JSON, JUnit and worker
paths. There is no catch-all conversion of `AssertionError`. An explicit
`raise AssertionError(...)` or an assertion inside the application still
produces an error. Exceptions evaluating an expression, its truth value or
its message propagate normally. If concurrent tasks raise an `ExceptionGroup`, classification uses the
original tree before clipping diagnostics. A group with only Snektest
assertion failures counts as one failure (or XFAIL); an unexpected exception
anywhere in the tree makes it an error. Teardown errors retain their own
attribution.

- Direct comparisons use the operator written, including `is`, `in`, and
  their negations. For chains up to eight links, each successful right operand
  becomes the next left operand. Only reached operands are evaluated, once,
  in order. A failure shows the failing pair.
- A top-level `and` identifies the first false clause, includes the operand
  detail for a direct comparison, and gives the full assertion as context
  when it fits. Later clauses do not run. The rewrite examines only immediate
  clauses, with a combined budget of eight checks (each comparison link
  counts separately). Larger conjunctions and chains, and other predicates
  such as top-level `or` and `not`, keep Python's conditional evaluation and
  show the expression without intermediate values.
- A reached direct truth check raises `TypeError` when its value is a native
  coroutine. This applies to calls, names, attribute/subscript access and
  `await` expressions, as the whole predicate or an immediate clause of an
  eligible top-level `and`. Write `assert await check()`, not `assert check()`.
  The guard doesn't inspect comparisons, nested boolean expressions or `not`,
  or reject other awaitables. It neither awaits nor closes the coroutine.
- `==` uses the existing [bounded equality explanations](equality-diagnostics.md)
  after the comparison, not another call to `assert_eq`. The helper retains
  its original `!=` test and `msg=` replacement semantics. These are not
  identical for every object or message.
- A statement failure stores a complete message, not live operands for later
  inspection. Each source excerpt is limited to 800 UTF-8 bytes, string context to
  1,000 characters, and the total diagnostic to 8,000 characters. Non-string
  messages and other operators use safe previews of exact builtins. The
  formatter doesn't call arbitrary `repr` or replay expressions. User-written
  message expressions can still execute code. Diagnostics can expose data;
  there is no redaction guarantee.
- Temporary bindings use names that cannot be Python identifiers. References
  are cleared before the next clause and even on exceptions or cancellation.
  As with other instrumentation, frame introspection, reference counts and
  exact object finalization timing can differ. Do not rely on `locals()`
  contents or mutate the compared objects
  in the assertion message.

Consumer checks are in `tests/meta/test_native_assertions.py` and
`tests/meta/test_conjunction_diagnostics.py` and
`tests/meta/test_coroutine_assertions.py`.
`tests/meta/test_distribution_artifacts.py` exercises the
installed wheel and source archive under normal and forced lazy imports.

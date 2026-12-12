# Fixture deferral: separate timing from ownership

Decision for the [breaking-change draft](../breaking-change.md): **don't
add `.defer()`**. Keep scope on the fixture definition. The registry still
sees exactly the same fixture when a helper calls it later.

- **Explicit handles:** `server.defer(port=0)` could preserve the signature
  with a callable protocol and a second method sharing a ParamSpec. Good
  for early binding and existing handle consumers. But making that handle
  double as a context manager introduces a second lifetime contract.
- **Free binding function:** `defer(server, port=0)` could separate the
  managed request from context management. This still needs a new binding
  interface and handle types for a job ordinary functions can do.
- **Pass a function:** `base_url=server` or `base_url=lambda: server(port=0)`.
  Use a named helper for composition, e.g. the async GraphQL URL in
  [test_service.py](test_service.py.txt). The schema module knows which
  slots support providers. No special treatment for callable test inputs.
  Argument evaluation moves inside the helper; avoid closing over a changing
  loop variable. Passing a value to an ordinary helper is simpler when
  no deferral is needed.

This last option retires public handle consumers in the proposal. A consumer
that actually needs fixture metadata or a portable request, rather than a
way to get a value inside a running test, would be a reason to revisit it.
No provider object needs to travel between processes: workers import the
declarations, and run fixtures retain their existing publication rules.

## Why use ordinary context managers in scripts?

[One transaction generator](ownership.py.txt) inserts a row before yielding,
then the caller raises inside the block. Under Python's `contextmanager`
the transaction rolls back. Through today's standalone Snektest handle,
the row commits even though the same exception escapes the block.
The handle advances the generator normally on exit; it doesn't throw the
exception through its yield. The database therefore sees normal completion.
This demonstrates a risk of **reusing the current handle**, not an inherent
limitation of all possible deferred interfaces. Changing that behavior
would itself require a decision about suppression, cleanup and compatibility.

For standalone ownership, write an ordinary context manager and pass
dependencies explicitly. A fixture can use that manager internally.
An outer test failure doesn't become an exception in a fixture's generator;
keep outcome-sensitive transaction blocks at the point of use.

## Focused check, not another author study

The [patch](prototype.patch.txt) is only for a temporary copy. It extends
the Direct adapter to delegate run scope to stock Snektest and changes
the schema resolver and its public stub. It does **not** implement the
entire proposal or remove the internal handle machinery. No installed files
are modified. The standalone transaction probe uses the stock decorator.

Observed on CPython 3.15 with strict ty 1.4.0:

- Collection listed both selectors without acquiring anything. Real HTTP
  requests reached an asyncio loopback server and carried the account header.
  Both OpenAPI and GraphQL passed locally and under `-n 2`. Local event order
  was one run tenant, one session server, two separate header lifetimes
  around GET and POST, then server and tenant teardown. With workers, the
  two processes each opened and closed a server; only one tenant was set up.
  Workflow declarations share the resolver but were not executed here.
- The standalone script opened and closed the server without a runner.
  A deliberately failing header provider produced the original
  `ValueError`, no request, and both server and tenant teardown.
- [Negative typing probes](bad.py.txt) produced seven diagnostics across
  six invalid expressions, including a bare coroutine, required arguments,
  wrong keyword and wrong return type. The final synchronous call is
  correctly typed as a dictionary. **ty can't know it is too early.**
  [Executing it at import](test_eager.py.txt) failed collection before
  setup. Direct currently reports an internal registry error. The draft
  calls for a fixture error with a suggestion to pass the function.
- Separately, the draft's extracted SQLite manager and wrapper ran with
  `aiosqlite` 0.22.1, the standalone script and the eight grid-variant inbox
  cases. The new schema example passed against this loopback service.
  This checked the wiring, not a production inbox HTTP implementation.

## Reproduce the probes

From the repository root, Linux with the locked development environment,
Bash, patch and ripgrep. The final two runner commands and negative ty
check deliberately report errors. Look at the logs for lifetime ordering;
worker interleaving may vary. The temporary directory is left for inspection.

```bash
set -eu
lab=$(mktemp -d)
bench=benchmarks/interface_design
probe=$bench/deferral
bin=$PWD/.venv/bin
cp -R snektest "$lab/"
for src in "$bench"/frameworks/{direct.py,direct.pyi,_cases.py}.txt "$probe"/*.py.txt; do
    cp "$src" "$lab/$(basename "$src" .txt)"
done
cp "$probe"/{api.json,schema.graphql} "$lab/"
"$bin/python" -c 'from benchmarks.interface_design.prepare import CONFIG; print(CONFIG)' > "$lab/pyproject.toml"
patch -d "$lab" -p0 < "$probe/prototype.patch.txt"
cd "$lab"
"$bin/ty" check --python "$bin/python" snektest/schema.py snektest/__init__.pyi test_*.py script.py ownership.py
"$bin/python" ownership.py
"$bin/python" -m snektest --collect-only test_service.py
test ! -e events
"$bin/python" -m snektest test_service.py
mv events local.log
"$bin/python" -m snektest -n 2 test_service.py
mv events workers.log
"$bin/python" script.py
mv events standalone.log
"$bin/python" -m snektest test_failed.py || test "$?" = 1
mv events failure.log
"$bin/python" -m snektest --collect-only test_eager.py || test "$?" = 2
test ! -e events
"$bin/ty" check --python "$bin/python" --output-format concise bad.py || test "$?" = 1
rg . *.log
```

# Embedding Snektest

For a working example, the [external Neovim prototype](https://github.com/crpier/snektest/blob/main/benchmarks/editor_loop/README.md)
combines collection metadata with CLI runs, captured output, failure navigation
and an interactive debugger. It's an experiment, not an installed plugin.

Use `await collect(targets)` for a picker or editor, and `await run(targets)` for
execution. If you don't need a preview, call `run` directly. Both take a path or
selector string, a filesystem `Path`, or a nonempty sequence of either. Use a
string for `test_parametrize.py::test_price[small]` and `"."` to request discovery
from the current directory. `::` is reserved in discovery paths, not in case IDs.
After Git-ignore filtering, CLI and embedding discovery raise `CollectionError`
for a test file whose discovery path contains `::`, before importing it and even
with `--allow-empty` or `allow_empty=True`. A clean symlink alias can point to a
canonical path containing `::`. Target order and repeated occurrences are preserved.

`CollectionResult` is a frozen snapshot: `.tests` is a tuple of `CollectedTest`
rows, `.selectors` is their selector tuple, and `.output` and `.warnings` describe
imports, not test bodies. Each row has an absolute discovery `.selector` (retaining
symlink aliases) and a canonical absolute `.path`. The optional, 1-based `.line`
points to the first decorator or definition; `.registration_line` points to the
`.case(...)` call. `.ordinal` is the zero-based occurrence. Rows also expose
`.function_name`, `.case_id`, `.markers`, `.mutex`, and `.expected_failure_reason`.
Pass selectors back unchanged in the same project and environment; don't rebuild
them from `.path` or assume they'll survive renames, case edits, or changes to
symlink targets.

To try a picker and inspect an exact case, save `snektest --example parametrize`
as `test_parametrize.py`. Save this separate consumer as `pick_case.py` and run
`python pick_case.py` in the same environment. To see the failure and explicit
rerun paths, change the expected price for `small` in the test file and call
`main(rerun=True)` from the script's entry point.

<!-- snektest-doc: skip-run -->
```python
import asyncio
from pathlib import Path

from snektest import collect, run


async def main(*, rerun: bool = False) -> int:
    choices = await collect(Path("test_parametrize.py"), keyword="test_price")
    for row in choices.tests:
        print(row.selector, row.path, row.registration_line or row.line)
    picked = next((row for row in choices.tests if row.case_id == "small"), None)
    if picked is None:
        return 2

    first = await run(picked.selector, timeout=5.0)
    for case in first.test_results:
        diagnostic = case.exception
        if diagnostic is not None:
            print(case.selector, diagnostic.type_name, diagnostic.message)
    if rerun and first.rerun_selectors:
        repeated = await run(first.rerun_selectors, timeout=5.0)
        print("Rerun exit:", repeated.exit_code)
    return first.exit_code


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
```

`run` collects again and returns the existing `RunResult`; the snapshot doesn't
hold executable tests or pin their source or state. `TestResult.selector`
identifies a completed occurrence. `TestResult.exception` is an immutable
`ExceptionDiagnostic` for a failed or errored outcome or assertion-backed XFAIL,
not a live exception or separate teardown diagnostic. `RunResult.rerun_selectors`
lists completed actionable occurrences in order, once per occurrence: failures,
errors, XPASS, or function teardown failures. It keeps duplicates but excludes
session/run teardown failures and cases not reached by fail-fast. An empty tuple
can still accompany a failed run. These are selectors, not shell commands or
saved settings. Snektest never retries implicitly; guard the empty tuple and pass
the desired settings explicitly on any rerun.

The caller owns the running event loop and startup policy. Use matching native
asyncio (default) or Trio (`backend="trio"`, with the Trio extra). Await calls
serially in each process: capture and runtime hooks use process-global state.
`collect` imports tests off the loop thread in the current process. Importing
project code can have side effects; collection isn't a sandbox and recollection
is not a reload of arbitrary dependencies. Each local call removes its own
synthetic test packages from `sys.modules` after collection or execution,
including on failure. If you cancel during import, cleanup waits for the
import thread to finish, not necessarily before cancellation reaches you.
Neither API applies CLI project settings or writes reports. Both accept
`keyword`, `mark`, `allow_empty`,
`capture_output` (default `True`), and `backend` explicitly. `run` also accepts
`workers` (omit for local execution or specify a positive count or `"auto"` for
spawn workers), `timeout` (finite positive seconds, or `None` for no async body
limit), `typing_config` (a native ty config `Path`), and `fail_fast`.

Invalid input, including a missing path, malformed keyword, or invalid timeout,
raises `BadRequestError`. Imports that fail, missing explicit functions/cases,
and unintended empty selections raise `CollectionError` with collection
diagnostics (including `.collection_output` and `.collection_warnings`).
`allow_empty=True` permits a valid request with no matches; it doesn't permit an
empty target list, blank target, or missing explicit function/case.

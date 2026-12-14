# CLI observations for the internal architecture review

These reproduce **pre-fix behavior at `65052cf`**, not golden tests. On the
updated checkout expect both JUnit captures in every mode, the original error
and same-process follow-up for malformed notes, and exit codes 7, 2, 2 in
both interruption modes. See the
[review and proposed regression criteria](../../../docs/architecture-review.md).
Linux, CPython 3.15.0, locked checkout `65052cf`. No model grading. The cases
are synthetic; run them in a disposable directory. Some commands intentionally
exit nonzero, and the malformed-note cases can crash an execution worker.

## Setup

From the checkout root after `uv sync --locked --group dev`, in Bash with GNU
`timeout` available. Use a fresh directory for each replay. Review the three
`.py.txt` files before running them. The price example is the existing consumer
from `tests/meta/test_compact_console.py::test_compact_confirms_one_pass_without_showing_its_capture`.

```bash
cli=$PWD/.venv/bin/snektest
lab=$(mktemp -d /var/tmp/snek-review.XXXXXXXX)
echo "$lab"
for f in benchmarks/diagnosis_repair/architecture/*.py.txt; do
    cp "$f" "$lab/$(basename "$f" .txt)"
done
cd "$lab"
export XDG_CACHE_HOME=$lab/cache PYTHONDONTWRITEBYTECODE=1
timeout 20 "$cli" --no-cache --collect-only .
```

## Passing output in JUnit (12 commands)

Run the three commands in order. Examine each XML file for both testcase
`system-out` elements containing `captured pass output 2` and
`captured pass output 20`. Repeat with `--workers 1`, `--json-output` and
both flags, inspecting reports before overwriting them. The baseline belongs
to this scratch project only and intentionally has no opted-in regions.

```bash
timeout 20 "$cli" --no-cache --junit-output plain.xml test_price.py
timeout 20 "$cli" --no-cache --junit-output update.xml --update-benchmark-baseline baseline.json test_price.py
timeout 20 "$cli" --no-cache --junit-output compare.xml --benchmark-baseline baseline.json test_price.py
```

All commands exited 0 with two passes. Console plus JUnit produced two output
elements in plain mode and **zero** with update or compare. JSON plus JUnit
produced two in all three modes. One worker reproduced the local outcomes.

## Exceptions with malformed notes (16 commands)

Use a new marker path per invocation. Run `raising`, `none`, `normal` and
`broken-str` separately, always followed by `test_following` in the same
command. Use `-v` or `--json-output`, locally or with `--workers 1`.

```bash
BODY_LOG=$lab/raising-local-json.bodies timeout 20 "$cli" --no-cache --json-output \
  'test_exception_notes.py::test_exception[raising]' test_exception_notes.py::test_following \
  > raising-local.json 2> raising-local.err
```

Every command exited 1. `normal` (a real note) and `broken-str` (a failing
message formatter) kept the original exception type and the second test passed
in the same process. With a raising note getter or a `None` result:

- Locally, only the first marker was written. Console printed a secondary
  exception with zero completed tests. JSON stdout was zero bytes, with a
  chained traceback on stderr. The original error was not a structured result.
- With one worker the first test became a synthetic `RunInfrastructureError`.
  The second test passed with a different PID. JSON still parsed; the worker's
  raw traceback was in `uncaptured_output` rather than the test exception.

## Body exit and progress (six commands)

Run each of `seven`, `none` and `text` once per mode with fresh sidecars:

```bash
timeout 20 "$cli" --no-cache --progress-output none-console.jsonl 'test_body_exit.py::test_body_exit[none]'
timeout 20 "$cli" --no-cache --progress-output none-json.jsonl --json-output 'test_body_exit.py::test_body_exit[none]'
```

Inspect `$?` after each command, the last JSONL record and, for JSON mode,
the error document. Console codes for `seven`, `none`, `text` were 7, 0, 1;
JSON codes were 7, 2, 2. Every sidecar ended with `run_finished` and status
`interrupted` with the code of its own process. None was a completed test run.

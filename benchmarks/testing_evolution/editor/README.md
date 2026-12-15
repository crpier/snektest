# From a failing CI report to a checked repair

Two local CI simulations using the development wheel at `9ed4d86`, Linux
CPython 3.15.0, and a headless Neovim 0.12.6. This is a workflow exercise,
not a blind trial, a comparison of editors or an estimate of human reading
speed. The settlement case came from a known archive. The cashbook case was
written for this exercise. History was intentionally shared within one private
project per experiment. **A different machine's CI log doesn't populate your
local `--failed` list.**

## Four different failures from one report query

A two-worker run of the [combined settlement suite](../../settlement/RESULTS.md)
with the `live-balance` fault produced four failures in eight cases: historical
export, retry, queued recovery and in-flight recovery. These were CSV byte
mismatches, not stuck workers. In the first row of the history example the
posting was 600 cents; the balance was 430 instead of 600. A retry example
showed 400 instead of 410. This suggested a final balance substituted for a
per-posting balance. That was a hypothesis, not proof of which process erred.

1. Previewing `--failed` listed all four. Copying the historical export's
   `Rerun:` invocation with the same worker count, adding `--no-cache` and
   requesting JSON, reproduced the first differing byte at offset 95. Progress
   showed the case body and fixture lifetime, not the contents of the report.
2. The [editor prototype](../../editor_loop/README.md) ran those four via
   `:SnekFailed` locally. `f` went to the byte assertion (line 239), `d` to the
   declaration (line 189). `:SnekNearest` and `:SnekRerun` both reproduced it.
   The test had already verified the historical ledger rows before starting the
   exporter. That narrowed the search to reading or rendering them.
3. Source inspection established that the report subprocess selected a joined
   **account** balance instead of the **ledger row** balance. Removing the join
   and selecting the ledger columns fixed the focused run and all eight cases
   with two workers. Tests were unchanged. The actual repair spelled out the
   column list rather than using the reference's `POSTINGS` constant; it was
   behaviorally verified, not byte-identical to the reference.

From the first console read, the recorded monotonic intervals were **16.0 s to
triage**, **131.3 s to a written source diagnosis** and **191.6 s through the
related checks**. They include automation, tool wait and agent interaction.
The original CI command took 18.0 s before this clock started. The focused red
run took 3.88 s; the successful editor sequence took 27.77 s (19.95 s for
history, 3.78 s for nearest, 3.89 s for rerun). The focused green and full
related checks took 4.25 s and 20.06 s. These command times are included, not
additional.

Keep the failed attempt: a 16.5 s **driver** wait expired during the first
serial editor replay. The supervisor had to clean up two descendants and a
private case root. The second driver allowed 32.5 s per operation. The editor
copy used direct job termination with the outer supervisor owning descendants;
this is not evidence that the standalone adapter or fixture cleanup contained
the interruption. No application deadline or assertion was changed. Use the
[supervised replay](../../settlement/README.md) with `--mode workers --shape
both --fault live-balance` for a fresh reference/fault contrast. It uses
`--no-cache`, so it checks the behavior, not the editor history sequence.

## A saved failure turns green with no repair

The second incident uses two ordinary cases, each creating a new cashbook.
Both use the same receipt number. Set `PY` to an absolute installed-wheel
Python and run in Bash from this directory. The first, reversed replay and
forward commands intentionally exit 1.

```sh
lab=$(mktemp -d)
cp cashbook.py.txt "$lab/cashbook.py"
cp test_cashbook.py.txt "$lab/test_cashbook.py"
(
  cd "$lab" || exit 2
  export XDG_CACHE_HOME="$lab/cache"
  "$PY" -B -m snektest --reverse test_cashbook.py
  "$PY" -B -m snektest --failed --collect-only
  "$PY" -B -m snektest --failed
  "$PY" -B -m snektest --failed --collect-only
  "$PY" -B -m snektest --no-cache --reverse test_cashbook.py
  "$PY" -B -m snektest --no-cache test_cashbook.py
)
```

In reverse order beta passed, then alpha errored. The printed `Rerun:` picked
alpha alone, which passed. So did `:SnekFailed` in Neovim. The completed
singleton run replaced history with an empty list. There was no traceback to
navigate; `d` still reached the case declaration, and picking alpha again
stayed green. The original console's **`Replay order:`** reproduced the failure.
Forward order changed the victim to beta. The first attempt to automate this
editor sequence had a missing message filter in the driver; it was not a
product failure. A fresh run with a nonempty filter confirmed the navigation
and empty history. The sequence spanned two sessions, so there is no comparable
time to diagnosis for this incident.

The application kept receipts in a class dictionary indexed only by key. That
shared state outlived each book. Use an instance dictionary indexed by tenant
and key. Clearing the dictionary in test teardown would mask the defect. A
passing singleton proves only that selection, not that the original problem
went away. Save the original order command before investigating; use
`--no-cache` on exploratory CLI runs to keep the prior selection.

To check the [repair](fixed.py.txt), keep the two original rows unchanged.
The [additional controls](test_business.py.txt) distinguish two possible
partial fixes. The broken version returned a receipt without crediting a
second book (`0 != 12`), rejected a valid second tenant, and correctly rejected
a conflicting amount in the original tenant. The corrected version passed all
five tests in both orders and passed `alpha → beta → alpha`.

```sh
cp test_business.py.txt "$lab/test_business.py"
cp fixed.py.txt "$lab/cashbook.py"
(
  cd "$lab" || exit 2
  export XDG_CACHE_HOME="$lab/cache"
  "$PY" -B -m snektest --no-cache --collect-only .
  "$PY" -B -m snektest --no-cache .
  "$PY" -B -m snektest --no-cache --reverse .
  "$PY" -B -m snektest --no-cache test_cashbook.py 'test_cashbook.py::test_first_post_and_replay[alpha]'
)
```

# Maintenance and fresh authoring with project guidance

On the SQLite maintenance task, both Snektest authors detected both ways a
delete operation could remove the wrong row. Each pytest author detected only
one. On the async feed task, the first pair tied; the second pytest suite caught
one more fault. **All four async suites timed out on the same cancellation bug.**
The most useful follow-up was changing what to observe first, not adding another
fixture or a longer deadline.

## What was measured

Eight independent GPT-6.2 Sol (medium) sessions in two waves of four concurrent
jobs, on Linux, CPython 3.15.0, strict ty 1.4.0, Snektest `926c7d7` or pytest
9.2.0 with pytest-asyncio 1.5.0. [Assignments](jobs.json) were fixed before
dispatch, reversing task and framework order in wave two. Both scenarios and
fault inventories were reused from the [comparison study](../comparison/SCORING.md);
these are fresh submissions, not new subjects. This small, one-file maintenance
exercise isn't a project migration or the separate SQLite-free study in #124.

- **Repo:** append to one typed test without changing any starter bytes, using
  the existing session store, rollback fixture and helper. Each [Snektest](starter-snektest.py.txt)
  and [pytest](starter-pytest.py.txt) starter witnessed only `lookup_spaces`.
  Subtract that witnessed set, not just a point. Require the original selector,
  trace and detection to survive. Report duplicate-recovery faults separately.
- **Updates:** write the suite from scratch against an async latest-value feed.
  No starter credit. Each topic has its own revision counter; readers wait for
  a revision strictly newer than their cursor.
- **Product guidance:** the [prompt templates](prompt.txt) used native Python
  assertions in both arms. T3 manually appended the job's staged project pointer,
  not the full guide. Snektest offered its packaged skill and offline CLI docs;
  pytest offered the comparison guide. Original guidance manifest fingerprint:
  `31f11cc41c1a751af7c44a0f5c6a26b18c3af2604702dfbbc8ecd2b45a184a17`.
  Offline Pi discovery found the expected local skill only in Snektest jobs.
  Tool arguments in each arm mentioned its respective skill file or guide. This
  does not measure automatic activation, successful reading or adherence.
  Authors had separate workspaces by instruction, not a sandbox: T3 started
  with the parent checkout's working directory and project instructions. This
  was not blinded. No prior solutions, grading feedback or faults were supplied.
- **One check plus one optional revision.** No retries or interventions. All
  eight responded. The check saved source, strict ty and reference exit codes;
  no edits after the last check. Both waves finished before independent grading.
  The scorer requires two clean reference runs with identical selectors, a hit
  on changed behavior and an isolated failing assertion with a passing reference
  counterpart. A timeout alone earns no credit. See [scoring](../comparison/SCORING.md).

## Results

All final submissions passed strict typing and both reference runs. All four
maintenance suites retained the starter and passed the full lifecycle audit.
Each cell names the job, then the number of **new** primary detections.

| Task | Wave | Snektest | pytest | Additional recovery detections |
| --- | ---: | --- | --- | --- |
| Repo maintenance | 1 | job01 · 4/4 | job00 · 3/4 | 2/2 each |
| Repo maintenance | 2 | job06 · 4/4 | job07 · 3/4 | 2/2 each |
| Updates fresh | 1 | job02 · 3/4 | job03 · 3/4 | — |
| Updates fresh | 2 | job05 · 2/4 | job04 · 3/4 | — |

- Deleting the middle of three rows (job01), or testing both ends (job06),
  distinguishes the requested row from both “always first” and “always last”.
  Deleting just one end of two rows leaves one implementation indistinguishable.
- Job05 published an unrelated revision **equal** to the cursor. It couldn't
  expose a bug accepting an unrelated **newer** revision. The other three
  suites reached and independently witnessed that fault.
- Cancellation could silently erase the last value. All four suites tried to
  read that value after cancellation. That read then waited for the very update
  the test hadn't published yet. Counting any red run would raise Updates from
  5/8 to 7/8 for Snektest and from 6/8 to 8/8 for pytest, but would conceal this
  diagnostic gap. The timeouts are not counted as assertion witnesses.

All eight first drafts ran successfully. Seven also passed strict typing; job05
used the deprecated `AsyncIterator` annotation on `@asynccontextmanager` and
changed it to `AsyncGenerator`. Jobs 02 and 03 strengthened green tests on their
second checks. No revision changed the witnessed sets. [Check codes](checks.json)
are `ty runner` in that order. [Results by fault](pilot-results.json) exclude
starter credit; [usage](usage.json) covers whole original sessions.

| Task · two sessions per row | Checks | Tool calls | Seconds | Total tokens | Cached reads | Output | Estimated USD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Repo · Snektest | 2 | 10 | 69.2 | 311,983 | 253,440 | 2,451 | 0.162 |
| Repo · pytest | 2 | 7 | 57.1 | 220,261 | 190,976 | 2,130 | 0.095 |
| Updates · Snektest | 4 | 17 | 181.4 | 561,825 | 491,520 | 7,388 | 0.249 |
| Updates · pytest | 3 | 11 | 149.6 | 333,607 | 299,264 | 5,697 | 0.144 |

Seconds are summed session elapsed times, not batch duration or human reading
speed. Numeric Pi estimates are not provider invoices. Cache reads, repeated
harness context and extra calls dominate totals. Both pairs of tasks used more
time and tokens with Snektest here; the design cannot separate framework,
guidance, context caching or individual author choices. Two pairs per task do
not establish a general ranking. Task and maintenance versus fresh mode are
confounded; don't pool detections or compare to historical sessions as if only
the skill changed.

## Diagnostic follow-up, not author credit

On disposable copies of jobs 02, 03 and 05, check the next publish's returned
revision **before** awaiting a potentially blocked read. After cancelling a
waiter on an existing topic, revision 1 instead of 2 exposed lost history in
all three. A separate check retained the old-text expectation. In job05 alone,
raising the unrelated topic to revision 3 against cursor 2 also exposed the
wrong wakeup. The copies reached 4/4 each, passed strict typing and both clean
reference runs, and produced isolated assertion witnesses. These were targeted
changes after inspecting known faults, not new discoveries or rescored authors.

## Replay without models

Review the inert `.py.txt` files before running: the scorer executes their code
with your permissions. From the repository root with the locked dev environment:

```bash
lab=$(mktemp -d)
export UV_CACHE_DIR="$lab/uv" XDG_CACHE_HOME="$lab/xdg"
replay() {
    uv run --locked --with pytest==9.2.0 --with pytest-asyncio==1.5.0 \
        python -B benchmarks/paired_pilot/replay.py.txt "$@"
}
replay "$lab/final"
replay "$lab/first" --first
```

The adapter reuses the checkout's comparison scenarios and scorer. It calibrates
both starters and compares final summaries with `pilot-results.json`. For revised
first drafts it checks reference validity and typing against first check codes,
not the final detections; inspect the emitted `pilot-results.json` and detailed
`scores/` for the actual evidence. Replay does not recreate guidance delivery,
authoring costs or the diagnostic follow-up. No transcripts are needed.

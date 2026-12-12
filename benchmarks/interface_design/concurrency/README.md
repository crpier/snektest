# Asyncio contenders: do helpers improve behavioral evidence?

**Keep the worked example. Keep the behavioral helper experimental.** The
helper produced the shortest median suites and no primary misses, but the
example-only arm had the most successful first checks. These tasks were
too easy to establish whether a new API reliably improves fault detection.

## Recorded outcomes

[Design fixed before dispatch](design.md) · [submissions and check history](attempts) ·
[isolated observations](results.json) · [review rubric](reviewer.md) · [reviews](reviews)

| Arm (12 suites) | First check | Final ty | Median lines | Caught all three | Isolated detections |
|---|---:|---:|---:|---:|---:|
| [Stock](base.md) | 7 | 11 | 81.5 | 11 | 35/36 |
| [Stock + example](example.md) | 11 | 12 | 66.5 | 10 | 34/36 |
| [Managed](managed.md) | 8 | 12 | 60 | 10 | 34/36 |
| [Behavior](behavior.md) | 9 | 12 | 50.5 | 12 | 36/36 |

All 48 passed two full reference runs and all 114 cases also passed alone.
First check requires both strict ty and execution. All 24 prototype authors
imported the assigned helper. The one final typing failure was a pair of
redundant optional-task checks in [a cache suite](attempts/flight/baseline/luna.py.txt).
It retains its runtime score per plan. Physical lines include blanks, not
helper code. Shorter isn't necessarily simpler.

Against Stock + example, per-block primary scores (wins/ties/losses; exact
two-sided sign test, ties omitted): Stock 1/11/0 (p=1), Managed 0/12/0
(p=1), Behavior 2/10/0 (p=0.5). Managed and Example missed different mailbox
defects despite identical scores. These exploratory tests are unadjusted;
the unit is a matched suite, not a fault. One sample per cell; the two
Behavior wins are both from the same model. Not evidence of equivalence or
superiority. Do not compare these rates to the earlier pool study: the tasks,
signals, prompts and scoring differ.

| Subset | First check | Final ty | All three | Detections |
|---|---:|---:|---:|---:|
| Mailbox | 9/12 | 12/12 | 10/12 | 34/36 |
| Manual clock | 12/12 | 12/12 | 12/12 | 36/36 |
| Reader/writer lock | 6/12 | 12/12 | 9/12 | 33/36 |
| Single-flight cache | 8/12 | 11/12 | 12/12 | 36/36 |
| Sol | 10/16 | 16/16 | 16/16 | 48/48 |
| Luna | 11/16 | 15/16 | 11/16 | 43/48 |
| Terra | 14/16 | 16/16 | 16/16 | 48/48 |

### What the five misses mean

All primary faults were reached. Two produced only green tests:

- [Managed mailbox](attempts/mailbox/managed/luna.py.txt) takes the original
  message *before* starting the replacement. Testing ordinary backpressure
  separately cannot catch cancellation expanding capacity.
- [Stock lock](attempts/rwlock/baseline/luna.py.txt) verifies cancellation but
  doesn't check continued exclusion before releasing the existing writer.

Three produced errors without qualifying assertions. Isolated diagnostic
reruns identified two in-process `TimeoutError`s (lock, Managed and Example).
The mutant removes a reader on cancellation; releasing it again leaves a
negative count, so a later writer never enters. No outer process timed out.
The [Example mailbox](attempts/mailbox/example/luna.py.txt) **did detect**
swallowed cancellation with an explicit built-in `AssertionError` inside a
group, not a Snektest assertion. The predefined rule excludes it. Counting
that one manually would put Example at 35/36, not change the recorded score.
In results.json, `error` includes in-process timeouts; `timeout` means the
outer deadline. There were no unreached primary faults.

**28 of Example's 34 detections were assertion-only groups.** Discarding
groups because the runner labels them errors would miss these witnesses.
The scorer checks a nonempty tree of Snektest assertion leaves, not traceback
text. No changes were made to production result classification. Additional
[scorer controls](classification.py.txt) cover direct and nested assertions,
mixed groups, clipped groups, timeouts and teardown alone. At the JSON
member cap the scorer now rejects the whole group conservatively: it cannot
see omitted siblings. This hardening did not change results.

### What reviewers noticed

Four fresh reviewers each saw one subject and three independently shuffled
sets of four suites, plus helper source, without prompts, hypotheses, author
names, results or keys. Syntax was visible. Reviews are qualitative, not
execution evidence. See [mailbox](reviews/mailbox.md), [limiter](reviews/ticker.md),
[lock](reviews/rwlock.md) and [cache](reviews/flight.md).

- A pending task may simply not have started. An already-set event may
  describe a previous attempt. Some suites repeat a check on a sticky event
  without arranging another admission check. Others clear it *after* a
  release, risking a lost notification. Green scores don't rule this out.
- Task ownership isn't resource ownership. Cancelling and draining a waiter
  cannot release a lock it already acquired. Some suites also use unbounded
  cleanup, scheduler yields or short timeout-based emptiness probes despite
  the instructions. Reference validity isn't a style or race-safety audit.
- The useful pattern is to clear the signal **before** the trigger, observe
  a fresh check, verify the contender is pending, then release and check its
  result. After cancellation, try a successor while the constraint still
  holds. [One lock example](attempts/rwlock/behavior/sol.py.txt) also manages
  successful acquisitions explicitly.

### Separate exploratory faults

After authoring and some review, before computing primary totals, we added
[one challenge per subject](extension.md). These are **not** primary,
independent replication or another training round. Stock caught 9/12,
Example 9/12, Managed 8/12, Behavior 10/12. All 12 caught overwriting a
held message. Four missed an extra credit *after* a successful handoff;
one missed a redundant computation returning the right result. Seven never
scheduled two writers against each other; the five that did all caught the
defect. Overall: 36 caught, five reached but passed, seven unreached.

A better next comparison would withhold the schedules, provide less
prescriptive contracts, and include retry signals that can be confused
with progress by another contender. Compare the worked example against
an assertion requiring an operation-specific fresh checkpoint. Repeat cells
before broadening the API. A generic task wrapper alone did not improve
paired primary scores here.

## Implementation and replay

[Managed](helpers/managed.py.txt) and [Behavior](helpers/behavior.py.txt)
stage as `probe.py` over the same [typed ownership code](helpers/_managed.py.txt).
The first separates waiting, checking and reading the result. The second
requires an event and checks pending state on entry; it adds a repeat
check for fresh checkpoints and a typed completion method. Both verify
cancellation and bound waits and cooperative cleanup. Neither proves
indefinite blocking, validates signal freshness, nor forcibly stops
uncooperative code. These are asyncio-only prototypes, not public APIs.

Four new [subjects](../scenarios) × three [models](../prepare.py) × four
arms. Seed 48016 shuffled blocks and arms, with fresh medium-thinking
authors in batches of 12. All got [the same prompt](../prompts/author.md)
and [base guide](base.md), plus their arm-specific material if applicable.
Stock had no worked example; the other three had comparable paused-printer
examples. This compares packages of guidance and API, not a factorial
test of each helper with and without examples. Scenarios explicitly describe
desired behaviors and expose deterministic events. One optional revision,
no coordinator retries. CPython 3.15.0 on Linux, ty 1.4.0, Ruff 0.17.7.

Use locked development dependencies from the repository root. No model or
pytest plugin is required. Review code before execution: work directories
and instructions are **not** an OS sandbox.

```sh
lab=$(mktemp -d)
study=benchmarks/interface_design/concurrency
uv run --locked python -m benchmarks.interface_design.async_study replay \
  "$study/attempts" --output "$lab/results.json"
cmp "$study/results.json" "$lab/results.json"
uv run --locked python -m benchmarks.interface_design.async_summary "$lab/results.json"
```

Replay runs controls first. The three worked examples run and pass strict ty;
substituting an integer-only consumer for the printed string produces
`invalid-argument-type` in each, without stubs or plugins. All 12 primary
and four exploratory mutations
have independently checked positive controls. Every candidate selector
runs in a fresh process against one fault at a time until the first
isolated witness with a recorded mutation hit. Replay reproduced the
archive byte for byte locally. Historical checks are read, not regenerated.

To run new authors use `async_study stage "$lab/work"` with the same
module prefix above. Dispatch each jobs.json entry to a fresh session with
its specified model. Then use `async_study freeze "$lab/work" --output
"$lab/attempts"` and replay that directory. The archive retains first
failures, prior sources and all final submissions; it normalizes local paths.

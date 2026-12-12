# Behavioral contracts: choosing a scenario vs checking it

**Neither a generic checklist nor two typed helpers improved total fault
detection here.** The helpers produced clear assertions for all 39 defects
their valid suites reached. But they did not help authors reach more
defects. An additional experiment removing checks from copies of those
suites found that preservation improved diagnosis of one kind of bug.
Conservation was redundant with other checks for this fault set.

[Design before dispatch](design.md) · [submissions and check history](attempts) ·
[results](results.json) · [reviews](reviews) · [prototype](probe.py.txt) ·
[post hoc removal results](ablation.json)

## Setup

Stock received the [base guide](base.md) and a [worked manual example](manual.md).
Checklist added [six questions](checklist.md) about preservation,
conservation, exclusivity, progress, isolation and persistence. Helpers
received the same questions and [the equivalent example using the API](helpers.md).
Stock is a strong comparator: it already illustrates before/after checks.
This is not a test of no documentation against documentation.

The two new subjects were [Stockroom](../scenarios/stockroom/spec.md)
(idempotent transfers) and [Lanes](../scenarios/lanes/spec.md) (concurrent
reservations). Neither prompt specifies test schedules. Seed 82017:
two subjects × three models × two repetitions × three arms. Each set
matches on subject, author model and repetition. Fresh sessions, medium
thinking, same tools, one optional revision, no rerolls. One Helpers
session [failed before submitting](attempts/nonresponses.json) during a
provider overload. Of 35 submitted suites, all passed strict ty. One
[Helpers suite](attempts/stockroom/helpers/luna-2.py.txt) expected a
destination receipt of 4 instead of 3; its reference failure scores zero
as planned. All 107 cases in the remaining 34 suites also passed alone.

## Primary results

Eleven complete sets, five faults per suite. **Discovered** means a passing
selector reached the triggering condition in a correct, instrumented
implementation. It measures exposure, not intent. **Caught** additionally
requires an isolated assertion on a single-fault variant. First check
requires strict ty and a green run. Lines include blanks, not imported code.

| Arm | First check | Valid | Median lines | Discovered | Caught | All five |
|---|---:|---:|---:|---:|---:|---:|
| Stock | 10/11 | 11/11 | 72 | 48/55 | 43/55 | 5/11 |
| Checklist | 10/11 | 11/11 | 78 | 45/55 | 43/55 | 5/11 |
| Helpers | 9/11 | 10/11 | 73 | 39/55 | 39/55 | 4/11 |

| Comparison | Discovery W/T/L | Exact p | Detection W/T/L | Exact p |
|---|---:|---:|---:|---:|
| Checklist vs Stock | 0/9/2 | .500 | 2/7/2 | 1 |
| Helpers vs Checklist | 2/5/4 | .6875 | 2/6/3 | 1 |
| Helpers vs Stock | 0/6/5 | .0625 | 2/5/4 | .6875 |

Two-sided sign tests, ties excluded, unadjusted. Small exploratory sample,
not evidence of equivalence or harm. The two repetitions are not independent
human populations. Among the ten sets where **all three** submissions
passed the reference (a supplementary restriction), discovery was 44, 41
and 39 out of 50; detection was 40, 40 and 39. The four-detection gap
in the main table shrinks to one when the failed set is excluded.

Across all submissions, Stock and Checklist each caught 48/60, Helpers
39/55. Discovery was 53/60, 50/60, 39/55. The 12th set adds a tie for
Stock vs Checklist on both measures. Available pairs involving Helpers
are the original eleven; scoring the provider failure as zero adds one
loss to Helpers on each measure against each comparator. Do not interpret
a provider failure as testing evidence. The summary command prints all
comparisons and per-model, task and repetition breakdowns.

### What escaped?

These are the 170 eligible suite/fault combinations, excluding the invalid
suite and the nonresponse. Clean trace and mutant hit flags agreed
individually. Of 142 reached, 135 produced qualifying detections (108
direct, 27 grouped); four stayed green and three raised timeouts.

| Subject / defect | Caught | Unreached | Green on defect | Other error |
|---|---:|---:|---:|---:|
| Stockroom: rejection loses stock | 16 | 0 | 0 | 0 |
| Conflict forgets a successful key | 13 | 0 | 3 | 0 |
| Retry returns current instead of historical receipt | 11 | 5 | 0 | 0 |
| Multi-unit transfer debits too little | 16 | 0 | 0 | 0 |
| Unrelated bin loses stock | 15 | 0 | 1 | 0 |
| Lanes: cancellation loses unused capacity | 6 | 12 | 0 | 0 |
| Double release credits another live reservation | 16 | 2 | 0 | 0 |
| Release corrupts another lane | 18 | 0 | 0 | 0 |
| Queued handoff invents a unit | 17 | 1 | 0 | 0 |
| Admission before enough units are available | 7 | 8 | 0 | 3 |

- Cancelling on a **full** lane cannot reveal the loss of unused capacity.
  In [this stock suite](attempts/lanes/stock/terra-2.py.txt), releasing
  one unit still leaves a two-unit waiter blocked. Cancelling it must leave
  the one free unit intact. A snapshot of zero before and after cannot
  distinguish correct behavior from resetting the free count to zero.
- [This transfer suite](attempts/stockroom/stock/luna-1.py.txt) compares
  counts after a conflict but never reuses the successful key afterward.
  Counts alone cannot reveal a lost binding. Similarly, immediate replay
  cannot distinguish a historical receipt from a fresh destination lookup.
- All three incidental results were in-process TimeoutError on premature
  admission, verified by separate isolated diagnostic runs. They did turn
  the suite red but did not satisfy the predefined assertion requirement.

Two fresh reviewers saw only [the rubric](reviewer.md), public subjects,
specs, support module and shuffled code, not assignments, scores, faults
or author names. [Stockroom review](reviews/stockroom.md) warns that several
operations under a single endpoint comparison can hide compensating changes.
[Lanes review](reviews/lanes.md) distinguishes a fresh capacity check from
proof of a successful reservation. Reviewer judgments are not execution
evidence.

## Post hoc: did the helpers change the result?

All 11 submitted Helpers suites used both helpers. On temporary copies of
the **ten valid suites**, [the removal script](../contract_ablation.py)
strips only the selected observation scopes, retaining body operations,
other context managers and ordinary assertions. A parse/unparse control
must preserve original fault observations and selectors. All 40 variants
passed strict ty and reference checks. This analysis was added after the
main results; it cannot tell us what authors would have written without
the API.

| Temporary variant | Scope sites removed | Assertion detections | Other errors |
|---|---:|---:|---:|
| Round-trip control | 0 | 39 | 0 |
| Remove assert_unchanged | 41 | 35 | 4 |
| Remove assert_conserved | 19 | 39 | 0 |
| Remove both | 60 | 35 | 4 |

The same 11 defects went unreached throughout. **No removal turned a red
case green.** In all four changed outcomes a rejected move erased stock;
without the preservation check, a later retry raised ValueError for
insufficient stock instead. The helper identified the bad state closer
to its source. See [an example](attempts/stockroom/helpers/terra-1.py.txt).
Independent diagnostic reruns confirmed the exception types.

## Interface implications

The [prototype](probe.py.txt) takes synchronous zero-argument observations.
Both `with` and `async with` compare after a normal exit, not during the
operation. Catch an expected exception inside the scope so the comparison
runs; unexpected errors and cancellation propagate without being masked.
`assert_unchanged` accepts immutable scalar values and nested tuples, not a
live list or dict. `assert_conserved` takes a plain integer total. Static
typing cannot exclude bool from int; the runtime rejects it. Neither helper
provides isolation from concurrent unrelated changes, checks intermediate
states or infers what to observe. No production API or ty plugin was added.

Prefer a concrete example that changes one relevant state before checking
persistence or cancellation. If revisiting an API, prioritize explaining
**which** public observation changed. There is no evidence here for a
separate conservation primitive over checking an unchanged integer.

## Replay

From the repository root with locked development dependencies (Linux,
CPython 3.15.0, ty 1.4.0, Ruff 0.17.7). Reviewed code only: temporary
directories and instructions are not an OS sandbox. No model calls needed.

```sh
lab=$(mktemp -d)
study=benchmarks/interface_design/contracts
uv run --locked python -m benchmarks.interface_design.contract_study replay \
  "$study/attempts" --output "$lab/results.json"
cmp "$study/results.json" "$lab/results.json"
uv run --locked python -m benchmarks.interface_design.contract_ablation "$lab/ablation.json"
cmp "$study/ablation.json" "$lab/ablation.json"
```

Use `summary "$study/results.json"` in place of replay to read existing
measurements. The [study](../contract_study.py) runs [helper controls](controls.py.txt),
worked examples, five negative type checks, scorer controls and ten independent
behavior witnesses before replay. [Subject variants](../subjects.py) use
the same branch for a trace and a fault: `_fault()` records a hit and returns
false or true. Per fault, stop at the first qualifying isolated selector
or exhaust the suite. Reference validity requires two green complete runs
with stable order and at least two unique selectors, each passing alone.
Historical check attempts are read from the archive, not regenerated.

For fresh authoring use `stage "$lab/work"`, dispatch each jobs.json entry
to a fresh session with its specified model, and use `freeze "$lab/work"
--output "$lab/attempts"` with the same module prefix. If necessary supply
`--nonresponses PATH` as in the [prior panel](../fresh/README.md). Replay
that new archive. The post hoc script targets only this recorded corpus.

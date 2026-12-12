# Do fresh checkpoints help authors discover concurrency bugs?

**They make an observation more trustworthy, but didn't make the tests
detect more defects than the event helper in this sample.** Most missed
defects needed a schedule the suite never exercised. Keep the helper
experimental; investigate how authors choose schedules before adding
more lifecycle methods.

[Design](design.md) · [nonresponse policy](analysis-note.md) ·
[attempts and history](attempts) · [isolated results](results.json) ·
[reviews](reviews) · [harness](../fresh_study.py)

## What changed

Unlike the [previous study](../concurrency/README.md), neither contract
lists test scenarios. The subjects are a [prepaid account](../scenarios/credits/spec.md)
and a [per-topic update feed](../scenarios/updates/spec.md). Each exposes
an optional, synchronous `checked` callback on each decision, including
retries. Every author got the same [base](base.md) and one paused-printer
example: [TaskGroup](example.md), [event assertion](behavior.md) or
[fresh assertion](fresh.md). No example demonstrated cancellation,
competition or a multi-step handoff. Compare these three packages, not
just the Python signatures. These tasks and faults differ from prior
experiments; the difference in raw scores is not a causal documentation
effect.

The [new prototype](probe.py.txt) takes a typed factory, binds a callback
to its asyncio task, and arms a new signal **before** the trigger. From
[a submitted suite](attempts/updates/fresh/sol-2.py.txt):

```python
async with assert_blocked(
    lambda check: feed.read("topic", 3, checked=check)
) as waiting:
    async with waiting.still_blocked():
        feed.publish("topic", "two")
    async with waiting.still_blocked():
        feed.publish("topic", "three")
    feed.publish("topic", "four")
    assert_eq(await waiting.completes(), (4, "four"))
```

The example starts with revision 1. Each inner exit requires a callback
from this operation since entry, not a prior set event. Wrong-task and
retired callbacks and overlapping scopes are rejected. No new callback
means a timeout, not a successful pending assertion. The signal cannot
prove *why* the operation woke, that it will stay blocked, or that its
callback honestly represents a decision. A later check by the same task
inside the scope can still be unrelated to the intended trigger. This
requires subject cooperation and is not a general scheduler. Keep triggers
synchronous when possible. The [shared task manager](../concurrency/helpers/_managed.py.txt)
bounds cooperative cleanup, not uninterruptible code.

## Evidence

Two independent repetitions × three author models × two tasks × three
arms, seeded order (61483), same prompt and check budget. Of 36 assigned
sessions, 32 submitted and **all 32 passed strict ty, both full reference
runs and every isolated reference case** (121 cases). All 21 helper suites
imported the assigned helper. There were [four nonresponses](attempts/nonresponses.json):
one provider overload and three authors declining over a perceived model
constraint. No retries. These are not test or type failures. Four different
blocks were incomplete; complete blocks skew away from Terra. The main
comparison uses only the eight blocks containing all three approaches,
as documented after dispatch but before scoring.

| Complete blocks | First check | Median lines | Reached | Caught | All four |
|---|---:|---:|---:|---:|---:|
| Stock + TaskGroup | 7/8 | 84.5 | 22/32 | 19/32 | 1/8 |
| Event assertion | 6/8 | 80 | 23/32 | 22/32 | 1/8 |
| Fresh assertion | 5/8 | 68.5 | 24/32 | 21/32 | 1/8 |

Fresh wins / ties / losses against Stock: 2/6/0 (exact two-sided sign
test p=0.5); against Event: 2/3/3 (p=1). On all available pairs: 2/7/1
and 2/4/3. Counting missing as zero as a sensitivity check only: 3/7/2
and 4/4/4 on 12 blocks (both p=1). Exploratory, unadjusted, ties omitted
from tests. The sample is too small to establish superiority or equivalence.

| All submitted | First check | Median lines | Reached | Caught | All four |
|---|---:|---:|---:|---:|---:|
| Stock + TaskGroup | 10/11 | 85 | 28/44 | 25/44 | 2/11 |
| Event assertion | 8/10 | 80 | 29/40 | 28/40 | 2/10 |
| Fresh assertion | 8/11 | 64 | 32/44 | 29/44 | 2/11 |

Physical lines include blanks, not imported code. First check means
strict typing and reference execution. Two initial Fresh failures expected
more spending than the account could afford; another tried a nonexistent
`.pending` method. All were revised. The two repetitions scored 43/68 and
39/60; Sol 36/44, Luna 26/48, Terra 20/36, with unequal mix and missingness.

### What escaped?

A detection requires the same isolated selector to hit the fault and
produce a Snektest assertion or a nonempty all-Snektest-assertion group.
The [original scorer](../async_study.py) stops at the first qualifying
witness; timeouts and incidental failures do not count. All eight faults
have independent [account](../scenarios/credits/positive.py.txt) or
[feed](../scenarios/updates/positive.py.txt) positive controls.

| Fault | Caught | Unreached | Reached, green | Other error |
|---|---:|---:|---:|---:|
| Admission on partial funding | 14 | 1 | 0 | 1 |
| Cancellation mints credit | 16 | 0 | 0 | 0 |
| Correct receipt, no debit | 14 | 0 | 2 | 0 |
| Two waiters spend the same credit | 6 | 10 | 0 | 0 |
| Inclusive cursor | 13 | 3 | 0 | 0 |
| Other topic leaks through | 10 | 6 | 0 | 0 |
| Cancellation erases existing topic | 0 | 12 | 0 | 4 |
| Corrupt second concurrent delivery | 9 | 7 | 0 | 0 |
| **Total** | **82** | **39** | **2** | **5** |

- **39/46 misses never hit the change.** Funding every job at once doesn't
  expose double spending under scarcity. Reading a value twice after
  publication doesn't prove broadcast to two already-waiting readers.
- The two reached-but-green suites checked the receipt, not the subsequent
  balance. In [one revision](attempts/credits/fresh/luna-2.py.txt) the
  author removed a mistaken follow-up spend rather than fixing the amount.
- Separate diagnostic reruns identified all five other errors as
  `TimeoutError`. Four suites did probe preservation of an existing topic
  after cancellation: reading its previous value hung on the mutant. These
  are genuine warning signals but not qualifying assertions. The independent
  control instead publishes again and checks the **new revision number**;
  resetting to 1 exposes the loss deterministically. No suite got all four
  feed defects. Six of sixteen account suites got all four.

Two independent [reviewers](reviewer.md) saw randomized suites and code,
not authors, scores, faults, prompts or hypotheses. Both favored arming
task-bound checkpoints. [Account review](reviews/credits.md) identified
the difficulty of checking who won scarce credit without assuming order.
[Feed review](reviews/updates.md) highlighted that a successful result
does not by itself prove a fresh callback on the final retry. These are
qualitative suggestions, not another scoring pass.

## Replay

From the repository root, locked Linux CPython 3.15.0, ty 1.4.0, Ruff
0.17.7. Execution runs authored Python, not sandboxed. Review unfamiliar
submissions before replay. No agent or external service needed.

```sh
lab=$(mktemp -d)
study=benchmarks/interface_design/fresh
uv run --locked python -m benchmarks.interface_design.fresh_study replay \
  "$study/attempts" --output "$lab/results.json"
cmp "$study/results.json" "$lab/results.json"
```

Use `summary "$study/results.json"` instead of replay to read existing
measurements. The new and prior async studies both replayed identically.
Controls include the three worked examples and incompatible consumer
type probes, [checkpoint misuse cases](checkpoints.py.txt), exception
classification and every positive control. Historical first checks are
archived rather than regenerated.

For new assignments run `stage "$lab/work"`, give jobs.json entries to
fresh sessions on the specified models at medium thinking and run
`freeze "$lab/work" --output "$lab/attempts"` with the same module prefix.
Only for missing submissions, supply `--nonresponses PATH` mapping
task/arm/model-repetition to the reason. No checked or partial source can
be silently removed that way. Replay the new archive. Preserve initial
failures, allow one optional revision and do not reroll missing sessions.

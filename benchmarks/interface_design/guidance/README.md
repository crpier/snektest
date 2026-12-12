# Does one example of testing recovery improve the tests?

**No clear gain in fault detection.** We changed an example in a short guide,
not the framework. Both groups caught 20 of 36 possible faults under the
[predefined rules](design.md). This small study cannot establish equivalence.
The better next target is tests of continued exclusion after cancellation.

## Intervention

[Standard](standard.md) and [behavior](behavior.md) use the same list, methods
and assertions. Standard tests success before a rejection. Behavior moves the
success checks after rejection and explains why. The examples are 397 and 399
characters. Both snippets passed strict ty and executed inside a Hybrid test.
Nothing mentions the hidden defects. The example is unrelated to the two
application domains. The jobs only differ within a pair in the guide, the
working path and the model's independent sampling. The instructions request
reading the guide; actual attention to the example was not measured.

36 new sessions in three batches of 12. All 18 pairs matched on task, interface
and model, with both assignments in the same batch, seeded order (26042).
Models were GPT-6.2 Sol, GPT-6 Luna and GPT-6.1 Terra, medium thinking.
All 47 attempts retained: 25 single submissions, 11 revised once. The authors
had no pilot results in their prompts. As before, directory separation and
instructions are not an OS sandbox; project instructions can prime authors.
CPython 3.15, Ruff 0.17.7, ty 1.4.0. No production interface change.

## Results

| Outcome | Standard | Behavior |
|---|---:|---:|
| First strict type + runtime check passed | 13/18 | 13/18 |
| Final strict ty | 16/18 | 15/18 |
| Valid final suites (also ty-clean) | 15/18 | 15/18 |
| Both faults caught | 8/18 | 8/18 |
| Median lines | 88 | 86 |
| Pool: extra permit on cancellation | 2/9 | 2/9 |
| Pool: extra permit on foreign release | 6/9 | 5/9 |
| Store: next insert silently discarded | 6/9 | 7/9 |
| Store: original lost on next insert | 6/9 | 6/9 |
| All assigned probes | 20/36 | 20/36 |

The behavior arm won 3 pairs, tied 13 and lost 2 on the 0–2 score (exact
two-sided sign test p=1). Restricting to the 13 pairs in which both authors
produced valid suites: 19/26 versus 20/26, 2 wins, 9 ties, 2 losses (p=1).
Only five primary pairs were informative for the sign test. The tests
are descriptive given shared model families and scenarios. Exploratory
standard → behavior totals out of 12 per model: Sol 11 → 10, Luna 0 → 2,
Terra 9 → 8. By interface: Classic 7 → 7, Plan 6 → 8, Hybrid 7 → 5.
Do not infer model or interface rankings from these subgroups.

All 30 valid suites hit the changed code for both probes at suite level.
That does **not** show they asserted on its effects. Standard: 20 isolated
assertions, five green survivors, four assertions that did not reproduce alone,
one timeout. Behavior: 20 isolated assertions, three green survivors, two that
did not reproduce alone, three other errors, two timeouts. Six invalid suites
contributed zero, not missing data. See [measurements](results.json),
[programs](attempts) and [first checks and revisions](attempts/history.json).

## What the reviews caught

Six new reviewers saw only [this rubric](reviewer.md), the clean subject,
assignment and three pairs in random A/B order. No guide, treatment key,
author identity or measured results. Withheld keys appear at the end of
[each review](reviews). They favored behavior in 12 pairs, standard in three
and tied three. This is a separate judgment of check quality, not an outcome
reclassification. Reviewers can be wrong and their three decisions need not be
independent.

- [Plan / Luna, store](reviews/repo-plan.md): the standard submission accepted
  an increasing ID without looking up the new record; the behavior submission
  found it again. Only the latter caught the dropped insert. Neither checked
  the old record *after* the new insert, so both missed its disappearance.
- [Hybrid / Sol, pool](reviews/pool-hybrid.md): the reviewer preferred the
  behavior submission but it scored zero. Two real Snektest assertion failures
  were reported as errors inside asyncio TaskGroup exception groups.
- [Classic / Terra, pool](reviews/pool-classic.md): checking that close rejects
  an outstanding lease did not prove the slot remained exclusive. Actually
  starting another borrower was more discriminating.

**Post hoc sensitivity check.** Re-examining all three incidental errors with
structured exception data recovered both Hybrid/Sol assertions, each with a
clean solo pass and an isolated failure on the fault. Only nonempty groups
whose leaves are all Snektest assertion failures qualify. No message scraping
or matching unrelated exception contexts. [Supplementary output](groups.jsonl).
This gives behavior 22/36 vs standard 20/36, 3 wins, 14 ties, 1 loss
(two-sided p=0.625). The primary scores remain untouched.

**Next test:** compare the generic recovery example to a domain-specific
concurrency example, holding the interface fixed. Coordinate a second borrower
while the original still holds the slot, verify blocking, then release the
original and verify progress. Distinguish cancellation from cleanup of the
other tests. Predefine treatment of grouped assertions, and use multiple
independent repetitions per cell.

## Reproduce

From repository root after the [pilot environment setup](../README.md), with
`bench=benchmarks/interface_design` and `$lab/extras` available:

```sh
uv run --locked python -m benchmarks.interface_design.guides replay \
  "$bench/guidance/attempts" "$lab/extras" --output "$lab/paired.json"
diff -u "$bench/guidance/results.json" "$lab/paired.json"
uv run --locked python -m benchmarks.interface_design.group_check \
  "$lab/extras" > "$lab/groups.jsonl"
diff -u "$bench/guidance/groups.jsonl" "$lab/groups.jsonl"
```

These replay archived code without model calls. Both outputs matched on a
second local execution. Timing-sensitive outcomes can vary. The supplementary
command uses the checked-in study and results. To create a new primary study:

```sh
uv run --locked python -m benchmarks.interface_design.guides stage \
  "$lab/work-pairs" "$lab/extras"
# Dispatch the entries of work-pairs/jobs.json independently as in the pilot.
uv run --locked python -m benchmarks.interface_design.guides freeze \
  "$lab/work-pairs" "$lab/extras" --output "$lab/pair-archive"
uv run --locked python -m benchmarks.interface_design.guides replay \
  "$lab/pair-archive" "$lab/extras" --output "$lab/new-paired.json"
```

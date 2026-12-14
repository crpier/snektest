# Did narrower guidance still reach test authors?

**Yes, but the candidate missed the adoption criterion.** All six maintainers
with the narrower instructions opened the staged skill before editing, as did
all six with the current instructions. All eight repairs passed on their first
check. In fresh authoring, one candidate test reached a defect and timed out
before checking an observable violation. That is not an assertion witness.
Keep the current project pointer and skill description. A single pair per task
cannot tell us whether the instruction caused the difference.

## What the assignments tested

The [application-repair study](../followup/README.md) suggested that a narrower
project instruction could avoid irrelevant framework lookups. Here the jobs
all required editing tests. The candidate [pointer](pointer.txt) adds review
as an explicit trigger and changes the skill [description](description.txt)
as well. The comparison is between two bundles, not two descriptions in
isolation. Both use the same skill body, local documentation launcher, topics
and examples. The control is the `65052cf` Snektest product configuration in
[stage_guidance.py](../../comparison/stage_guidance.py). Skill SHA-256:

- Stock: `c51d30998602f15418424ec5d3b59c4a7a0df9cce0972fc76610275c6e18e640`.
- Alternate: `0431ae99a84eb85299cf67fe7e82da62e0a3d73a3aa337f861f6d33834561dcb`.

The [decision rule](protocol.md) was fixed before dispatch: all six alternate
jobs must seek the skill, all four alternate repairs must be sound and reject
their respective controls, and neither writing task may lose an isolated
witness relative to stock. No replacement sessions or after-the-fact credit.

| Task | Stock job | Alternate job | Verified result |
| --- | --- | --- | --- |
| Repeated function fixture calls | 01 | 02 | Both kept one inventory for both actions and all four checks. |
| Pending asyncio watcher | 04 | 03 | Both cancelled in `finally` and joined via `TaskGroup`, including on assertion failure. Stock also checked liveness directly. |
| Misbound `@cases` row | 06 | 05 | Both named the keyword-only argument, keeping the signature and both selectors. |
| Imported `assert` in an expected failure | 08 | 07 | Both moved the comparison to the collected module. XFAIL on the defect, XPASS on the fix, ERROR on an unrelated application assertion. |
| Stockroom, new tests | 09 | 10 | Both 5/5 isolated witnesses. |
| Lanes, new async tests | 12 | 11 | Stock 5/5; alternate 4/5 and one timeout. |

All [repairs](repairs/README.md) identified the mistake in their final explanation;
this was not a CI-only triage task. Each last checked source was reviewed against
the specification and independently graded twice. Five deliberately inadequate
repairs passed the public check but failed private controls. All four
[author submissions](authors/README.md) passed their first public check and
strict typing. Both Lanes authors spent their second check adding coverage;
neither revision changed the set of isolated witnesses. Independent scoring
required two clean reference runs, a real fault hit and a reproducible assertion
on the exact selector, using the [existing scorer](../../comparison/SCORING.md).

## The missed observation

In [job 11](authors/submissions/job11.py.txt), releasing one unit lets three
contenders recheck their requests. Only the small request fits. The defective
implementation admits a four-unit request, so waiting for the small ticket times
out. The test **already had** the assertion that the larger requests were still
pending, but placed it after that wait. In a separate copy, moving the assertion
one line earlier exposed `not large.task.done()` as false and produced a fifth
isolated witness. No new framework feature, time limit or yield was needed.

This is not a general rule that a readiness event proves completion. Here the
rechecks were observed and the **too-large** requests were forbidden to finish.
When feasible, check the state that must already hold before waiting for progress
that a defect could prevent. This post-hoc replay does not change the score.

### Transfer to the bundled example

The [async example](../../../snektest/examples/async_tests.py) now illustrates
this pattern without depending on task scheduling. In a separate check of the
printed example, changing the revision increment from one to two sent the
notification to the wrong mailbox. The first check failed with `9 != 8`.
Moving just the revision assertion after the bounded read instead produced
`TimeoutError` after about one second. Both orders passed on healthy code.
Uppercasing only the delivered text failed the final payload check. These were
manual changes to disposable copies, not new author sessions or rescoring.
The skill description and project pointer did not change.

## Procedure and cost

Linux, CPython 3.15.0, ty 1.4.0, `65052cf`. Twelve independent GPT-6.2 Sol medium
sessions, four concurrent jobs per block: both [fresh writing](../../comparison/guides/fresh-prompt.txt)
pairs, then two blocks of two [repair](repair-prompt.txt) pairs (seed 59187 for
repair order within pairs). Each repair pair saw identical real CI output from
the starter. The limit was two checks, with no coaching. Original files except
`test_solution.py` were frozen. The operator verified checked bytes, reviewed
the changes with conditions visible, and scored after all twelve sessions.
One procedural deviation: initial inspection of the four completed writing
submissions and their tool requests happened **before** repair dispatch, not
after all sessions as planned. The repair prompt, criterion and scenarios were
not tuned from those observations.

Offline Pi listing in an isolated home found only the staged skill for each
job. T3 manually supplied the project pointer and available skill name, path
and description, **not** its body. The writing block also received runtime
settings for its provisioned environment. T3 sessions inherited checkout
instructions, were constrained by prompt rather than sandbox, and some directory
names identified the condition. Explicit requests and returned skill content
were checked in the tool records, including batched reads. CLI guide or example
requests were separate: stock 04/09 and alternate 03/05/07/10/11. Neither
review-only tasks nor automatic activation were measured.

| Six sessions each, summed | Stock | Alternate |
| --- | ---: | ---: |
| Public checks / failed checks | 7 / 0 | 7 / 0 |
| Top-level tool calls | 23 | 28 |
| Elapsed seconds | 239.951 | 245.319 |
| Total tokens | 754,783 | 917,274 |
| Cached reads | 581,632 | 781,312 |
| Uncached input | 164,628 | 127,086 |
| Output | 8,523 | 8,876 |
| Estimated USD | 0.472649 | 0.421063 |

[Numeric records](numeric.json) come from the comparison usage collector on
exact assignment-matched sessions. Elapsed time is summed across participants,
not wall time for the blocks. Costs are Pi estimates, not invoices. Large cache
mix differences, scheduling, the small sample and different tests written make
these unsuitable for estimating general savings. No transcripts are archived.

## Recheck without models

Review the synthetic consumer code first. From the checkout root in the
[provisioned environment](../OPERATOR.md#replay-the-completed-pilot):

```bash
bash benchmarks/diagnosis_repair/routing/repairs/replay.sh
bash benchmarks/diagnosis_repair/routing/authors/replay.sh
```

These verify the behavioral evidence, including the timeout and separate
one-line move. They do not reconstruct author sessions or measure usage anew.

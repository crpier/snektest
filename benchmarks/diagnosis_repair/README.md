# What could a maintainer diagnose from the failing test?

Six independent GPT-6.2 Sol (medium) sessions repaired three small Python libraries,
one per framework per defect. **All six found the cause before editing and passed
on the first repair.** This pilot cannot rank the frameworks by repair quality.
It does show where the default reports gave maintainers different evidence.

## What the log told them

| Defect | pytest | Snektest |
| --- | --- | --- |
| Score import during setup | [job01](submissions/job01/CI.txt) showed the input layers. The reader saw the retail maximum of 90 that would have made the range valid. | [job02](submissions/job02/CI.txt) named both fixtures and the application frames. The reader identified `70 > 60` and correctly said the log didn't establish whether the range was intermediate or final. |
| Partial receipt credit | [job03](submissions/job03/CI.txt) included the source and a truncated dictionary diff. The reader identified the one-unit paper line on credit C-35 and suspected rounding. | [job04](submissions/job04/CI.txt) gave the exact path `credits[1].lines[1].tax_cents` and `19 != 20`, but not the SKU. The reader located the discrepancy without guessing the cause. |
| Cancelled job during handoff | [job06](submissions/job06/CI.txt) included the cancellation schedule and repeated the test body when showing the exception chain. | [job05](submissions/job05/CI.txt) showed the stalled `await ticket`, its caller and the 0.65 s timeout. Both readers distinguished the blocked successor from the cancelled waiter. |

All six CI-only responses met the predeclared symptom-and-next-location criterion.
That **doesn't** mean all six identified the cause from CI. In particular, the
pytest setup report exposed a second bound which was invisible in Snektest's
single-line source excerpts. The correct response to missing evidence was to
state the uncertainty. No confidently invented detail was needed in either arm.

After source inspection, both maintainers in each pair explained the same
mechanism in their separately written `diagnosis.txt`:

- **Setup:** `_apply` validated an intermediate range. The repair validates the
  effective range after all layers while preserving individual option checks.
- **Receipt:** rounding each partial credit independently loses fractional cents.
  Both repairs took the change in rounded cumulative tax, per SKU.
- **Handoff:** cancellation after a ticket is awarded but before its waiter
  resumes can leave the occupied slot ownerless. Both repairs pass on an
  awarded slot without double-releasing a withdrawn, unawarded ticket.

Each `submissions/jobNN/` contains the report, initial `triage.txt`, diagnosis
and repair. The [case keys](assets/) describe acceptable explanations and
incomplete alternatives. One operator judged prose with the framework visible;
the executable verdicts below were checked separately.

## Controls and independent verification

The three cases are constructed, not production incidents. The application and
contract were identical within each pair. The two five-test suites use native
assertions and the framework's own fixture conventions. The async deadline was
inside the consumer, not a framework default. Each broken version failed on
one matching test under both runners; the rest passed. A known good repair and
a deliberately incomplete repair both passed the visible tests and strict ty
in every arm. The hidden checks accepted the good versions and rejected all
three partial repairs by assertion:

- Checking bounds only when a single patch supplies both misses an invalid
  effective range assembled from separate layers.
- Rounding ties to even violates the half-up rule.
- Passing on an awarded cancellation only when another ticket waits leaves an
  empty destination busy.

An initial preflight found that ty could not resolve the pytest-asyncio overlay
although the Python runner could. The operator now supplies the pinned packages'
search paths; the rules were not relaxed. All 18 public suite type checks then
passed. A disposable altered-test control was rejected before execution.

Each maintainer used exactly one check, with no failed attempts, test changes,
post-check source edits or suppressed type errors. Each reviewed repair passed
two independent grading runs. Each grade collected and ran **both** pristine
public suites, checked types in each, and ran the framework-independent hidden
checks twice in fresh processes. No change was required to Snektest or pytest.

## Effort

Times are seconds since the first user message. Triage and diagnosis are times
of tool calls writing the reports, not estimates of human reading time. Tokens
include cache reads. Costs are Pi estimates, not provider invoices.

| Job | Case | Framework | Triage | Diagnosis | Finish | Calls¹ | Total tokens | Cached | Output | USD |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 01 | Setup | pytest | 4.1 | 12.3 | 22.2 | 5 | 153,707 | 126,208 | 576 | 0.072 |
| 02 | Setup | Snektest | 3.8 | 16.4 | 27.1 | 7 | 204,549 | 148,736 | 727 | 0.132 |
| 03 | Receipt | pytest | 4.2 | 10.8 | 19.3 | 5 | 156,308 | 101,376 | 508 | 0.124 |
| 04 | Receipt | Snektest | 3.6 | 13.6 | 23.2 | 6 | 180,833 | 124,928 | 576 | 0.129 |
| 05 | Handoff | Snektest | 3.6 | 19.6 | 29.6 | 7 | 215,151 | 184,320 | 751 | 0.086 |
| 06 | Handoff | pytest | 3.8 | 11.9 | 26.4 | 5 | 160,675 | 152,576 | 591 | 0.036 |

¹ Top-level tool calls, not individual files in batched reads. [Numeric records](numeric.json)
use the comparison usage collector. An identical T3 task-role preamble was
removed from the first user message of temporary copies solely for prompt
recognition. No timestamps or usage fields were changed. The automated
collector marks diagnosis-before-edit **unverified** because it does not
interpret batched tool code or shell commands. Manual inspection of those
operations confirmed all six wrote triage first, read the spec, tests and app,
then wrote diagnosis before editing. No one opened other application files.

The three Snektest sessions used five more top-level calls in total. The
additional calls involved the skill and its availability or the async guide;
the pytest sessions went straight to the three project files. All six read
those three files in one batch. The difference in calls is **not** evidence
that the framework requires more source investigation. Different cache hits,
context size, skill use and generation length confound cost and speed. There
was only one reader per cell, with almost no room to improve repair success.

## Reproduce the checks without models

Review the consumer code first: replay is not a security sandbox. With the
[locked environment and cached extras](OPERATOR.md#replay-the-completed-pilot),
run `bash benchmarks/diagnosis_repair/replay.sh` from the checkout root.
It checks the controls, restores the submitted repairs in fresh workspaces and
compares both grading runs with [the frozen results](results.json). It does not
recreate the original sessions or score the prose automatically.

## Study boundaries and next step

[Protocol](PROTOCOL.md) · [Task template](prompt.txt) · [Operator instructions](OPERATOR.md)

Linux, CPython 3.15.0, `65052cf`, ty 1.4.0, pytest 9.2.0 and pytest-asyncio
1.5.0. Seed `318347` ordered the three pairs and the arms within them. Each
pair ran concurrently; no retries, coaching or interim scoring. T3 supplied
the staged project pointer manually; the checkout's developer context could
be inherited. Offline skill listing confirmed the intended availability, not
automatic activation. Instructions and separate folders are not a security
sandbox. No raw session transcripts are needed for replay.

The [multi-module follow-up](followup/README.md) tested an opt-in fixture
source excerpt and a narrower project pointer in eight fresh Snektest sessions.
The excerpt revealed useful inputs, but a control also exposed a nearby
sensitive literal. The narrower pointer reduced guide lookups on application
bugs. Neither change is part of the shipped framework. Keep the two studies'
results separate: they used different applications and answered different questions.

Subsequent checks and their decisions:

- [Routing safeguards](routing/README.md): all twelve maintainers opened the
  skill, but one new async suite timed out instead of witnessing a defect by
  assertion. The candidate missed the adoption criterion.
- [Fixture context in the local CLI](fixture_context/README.md): the disposable
  implementation added useful inputs in two of five reports, at the cost of
  retaining source and traceback state. The flag is not shipped.
- [Architecture probes](architecture/README.md): standalone reproductions of
  missing exception diagnostics, lost JUnit output and differing exit codes.
  These characterize runner behavior, not authoring performance.

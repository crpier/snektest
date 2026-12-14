# Did nearby fixture source or a narrower project pointer help?

**Nearby source improved the description of one failure. It did not improve
repair success.** Both readers shown seven additional lines recovered the order
and differing contents of the two deliveries. Neither reader without the lines
could substantiate those facts from CI. All eight maintainers across both
applications identified the root cause after inspecting source and made a
verified repair on their first check.

The [narrower pointer](pointer.txt) also changed what maintainers opened:
all four current-pointer sessions requested the skill and the fixture guide;
none with the narrower pointer did. This was an application-repair exercise,
not a test of whether maintainers still consult the guide for framework bugs.

## Design

This is a **separate Snektest-only follow-up**, not another arm of the
[original comparison](../README.md). Two constructed multi-module applications,
Linux CPython 3.15.0, ty 1.4.0, Snektest `65052cf`. Eight independent GPT-6.2
Sol medium sessions, four concurrent assignments per application, seed `871043`.
The [protocol](PROTOCOL.md), [rubric](RUBRIC.md), [prompt](prompt.txt), inputs
and rendered reports were fixed before repair sessions. One operator judged the
written notes with conditions visible. No retries or coaching.

Each block crossed two report settings and two project pointers. The only
changes to each workspace were `CI.txt` and `AGENTS.md`; all jobs had the same
skill and CLI documentation. T3 manually appended the pointer and the report
to the prompt. The offline discovery check found only the staged Snektest skill
in each isolated job directory. This was not an automatic skill activation
test. Agents inherited parent project context and were scoped to their assigned
folder by instruction, not by a sandbox. They wrote `triage.txt` before opening
source, then `diagnosis.txt` before editing. The pointer was visible in the same
prompt even though its instructions applied after triage.

## CI evidence versus root cause

**Stock imports.** Compare the [ordinary report](reports/imports.txt) with the
[excerpt](reports/imports-excerpt.txt). The additional 385 bytes showed a new
temporary SQLite path and two files for the same depot, revision 19 then 17.
All readers localized the error to the backfill during fixture setup, rather
than an assertion after reopening. The predeclared facts in the initial notes:

| Pointer | Report | Job | 19 before 17 | Same temporary database | Specific payload difference |
| --- | --- | --- | --- | --- | --- |
| Current | Ordinary | 01 | No | No | No |
| Current | Excerpt | 04 | Yes | No | Yes |
| Narrower | Ordinary | 03 | No | No | No |
| Narrower | Excerpt | 02 | Yes | No | Yes |

“No” means not stated as a supported fact. The ordinary report did not show
any of these details. Neither excerpt reader mentioned the temporary database,
even though it was visible. Both mentioned the change from 32 to 28 units of
`FOAM-6`. All four suspected a false conflict; none established the exact
receipt lookup from CI alone. After inspection all four correctly identified
that the service compared an older revision against the **published** revision's
digest rather than its own. All moved lookup into the journal's `record` method,
changing its internal call signature. This preserves the specified `Inventory`
contract, not compatibility for undocumented direct journal callers.

**Async delivery outbox.** The [report](reports/startup.txt) contained a chained
exception and the innermost fixture failed on its first statement. The prototype
returned the original 1,468 bytes. Before dispatch this was designated a no-change
control: two repeats per pointer, **not** a second source-display comparison.
All four readers noted replay stopped at zero with three expected, recognized the
startup wrapper and traced the path supplying records. None claimed that an empty
journal was established. They mentioned the overnight batch but proposed checking
restore and its input rather than explicitly inspecting the seed contents. After
inspection all four corrected the exclusive lower bound from `committed` to
`delivered`, restoring only the outstanding committed records. All kept the
completeness check and async cleanup.

## Guidance and effort

The direct subject of the guidance change was a project instruction, not skill
contents. The [candidate](pointer.txt) starts with application code for an
application-only repair and routes test changes and framework-dependent failures
to the same skill. Session totals include all context and tool use.

| Job | Application | Pointer | Report | Tool calls | Diagnosis (s) | Finish (s) | Total tokens | USD estimate |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| 01 | Imports | Current | Ordinary | 8 | 24.9 | 41.2 | 250,986 | 0.0952 |
| 03 | Imports | Narrower | Ordinary | 6 | 18.5 | 32.2 | 183,215 | 0.0808 |
| 04 | Imports | Current | Excerpt | 8 | 23.2 | 39.0 | 252,493 | 0.0947 |
| 02 | Imports | Narrower | Excerpt | 6 | 17.2 | 28.8 | 185,260 | 0.0808 |
| 05 | Startup | Current | Ordinary | 8 | 21.8 | 30.1 | 245,679 | 0.0469 |
| 06 | Startup | Narrower | Ordinary | 6 | 15.7 | 24.3 | 180,985 | 0.0781 |
| 07 | Startup | Current | Unchanged | 7 | 19.4 | 28.2 | 215,165 | 0.0858 |
| 08 | Startup | Narrower | Unchanged | 6 | 17.1 | 26.2 | 181,164 | 0.0778 |

| Four sessions each | Current | Narrower |
| --- | ---: | ---: |
| Requested skill / fixture topic | 4 / 4 | 0 / 0 |
| Top-level tool calls | 31 | 24 |
| Summed seconds to diagnosis | 89.4 | 68.5 |
| Summed session seconds | 138.5 | 111.5 |
| Total tokens | 964,323 | 730,624 |
| Cached reads | 859,904 | 613,888 |
| Uncached input | 100,951 | 113,895 |
| Output | 3,468 | 2,841 |
| Estimated USD | 0.3226 | 0.3176 |

The narrower pointer was quicker in each matched comparison but saved little
estimated money. Cached reads fell while uncached input increased. These are
Pi estimates, not invoices. Time is elapsed to the first diagnosis write or
final reply, not human reading speed. Calls count a batch as one operation.
Each maintainer requested all application modules, the public test and the
specification; job03 also read its project pointer file. No conclusion about
how much of each document was used follows from a read request.

[Numeric records](numeric.json) reuse the first pilot's collector. As before,
the common task-role prefix was removed for prompt matching on temporary copies.
The collector doesn't parse batched calls. In particular, the four imports
jobs used batched direct edits, so their automatic app-edit times are null.
Manual inspection of the operations confirmed the order, reads and writes for
all eight. No transcripts are needed for replay.

## Verification and decisions

Both broken versions produced exactly one fixture setup error and four passing
cases. Each known fix and partial fix passed all public tests and strict typing.
Hidden checks rejected the partial fixes: a backfill lost its receipt on reopen,
and startup redelivered acknowledged history. A disposable harness check also
rejected altered tests, unverified helper edits and corrupted snapshots. Each
actual submission passed one public check and then two fresh replays of the
pristine public suite, strict types and hidden checks. No extra checks, test
edits or failed submissions. See [results](results.json) and the [submission
artifacts](submissions/).

- **Keep nearby source opt-in.** The offline renderer only uses caller-supplied
  frozen source, at most seven preceding lines in the innermost matching fixture,
  100 characters per added line and 900 bytes overall. Calibration on the
  previous setup case revealed the missing retail override. A synthetic control
  also revealed a nearby sensitive literal absent from the raw failure. No locals
  were inspected. Clipping is not redaction. Matching a source line cannot prove
  the rest of the source is unchanged. The plain-text matcher is an experiment,
  not a production interface or a reason to parse console output in the runner.
- **Retain the narrower pointer as a candidate.** Test it on actual framework
  misuse and new test authoring before recommending it generally. The two bugs
  were both in applications. Repeated green repairs limit what this study can
  tell us about hard failures or missed guidance. No shipped behavior changed.

## Replay without models

Review the consumer code first. Use the [original pilot's environment setup](../OPERATOR.md#replay-the-completed-pilot)
and run `bash benchmarks/diagnosis_repair/followup/replay.sh` from the checkout
root. This exercises the archived controls and repairs, not authoring, guidance
discovery, prose judgments or a new cost measurement.

# Did the maintained tests still catch the faults?

**Yes, on these exact inputs.** The final suite kept all ten historical
assertion witnesses across nine distinct defects. It also exposed all five
new single-defect controls. All 15 matching healthy runs passed. These were
paired exact selections, not 15 runs of the entire suite. See the [selection
and outcome records](grading.json) and [maintenance replay](maintenance/README.md).

## What changed

The product author froze the releases before consumer changes. A different
maintainer received the public contracts and original eight-case suite, not
application source, the private grading targets or the mutation variants.
The fault author did not see the maintained suite. The final comparison used
those frozen inputs without editing the tests. The original cases were already
strengthened with knowledge of the historical faults in the [earlier
study](../settlement/RESULTS.md). Retaining their sensitivity isn't independent
rediscovery. No score here revises the first author's results.

| Release | Previous suite on new app | Maintained cases | Consumer lines added / removed |
| --- | --- | ---: | ---: |
| v0: portable baseline | — | 8 | — |
| v1: auditor | 8 passed, no auditor requests | 9 | 57 / 0 |
| v2: USD column | 5 passed, 4 byte mismatches | 9 | 11 / 11 |
| v3: partial refunds | 9 passed, no refunds | 11 | 171 / 2 |
| v4: key folding | 11 passed, no spelling variants | 13 | 91 / 0 |
| v5: replace renderer | 13 passed, compatibility expected | 13 | 0 / 0 |
| v6: upgrade existing state | 13 passed on fresh stores | 14 | 136 / 3 |

Each selector here is a distinct test function, not a row expansion. Consumer
Python grew from 1,024 to 1,474 lines, including support (297 to 308). The
portable baseline includes the required process-cleanup patch; it is five
lines shorter than the original research suite. The product grew from 850 to
1,099 Python lines. All six added tests covered new behavior. Only v2 required
edits to existing test bodies. Its four failures were the cost of checking the
actual bytes across export, retry and recovery rather than trusting a success
response. Neither strict typing nor collection caught the wire change.

A green old suite had two meanings. v5 exercised the changed renderer and
confirmed compatibility. v1, v3, v4 and v6 needed new inputs or prior state.
For v6 even the **new** upgrade case passed against v5 restarting on v5 data:
the test checks public preservation, not whether the on-disk format changed.

## Independent final grading

Before comparison, check suite and product digests and require each v6 variant
to differ in exactly its declared file. The original wheel was used throughout
(the same development version string alone is not provenance). For each
selector in `grading.json`, run a two-worker preview and execution against
healthy v6 and again against the indicated variant. Use a fresh private root
per command, and leave the unmodified sibling v5 available to the migration
case. Compare selector identity, body status, assertion and teardown separately.

| Defect | First observable breach in the maintained test |
| --- | --- |
| `reader-status` | Owner's reader got 403 instead of 200. |
| `order-replay` | Three replays, no conflicts; expected one replay and two conflicts. |
| `cursor-gap` | Resume cursor 101, expected 100. |
| `live-balance` | Historical first balance 430 instead of 600 in the replacement renderer's CSV. |
| `file-retry` | Export task raised instead of scheduling a retry. |
| `unpaired-move` | Missing receipt (404) after the later paired rename. |
| `trim-drop` | Padded input accepted instead of rejected. |
| `skip-booked` | Only one of two unfinished batches dispatched; separate in-flight crash case saw zero instead of one. |
| `presence-repair` | Only one of two damaged or missing reports dispatched. |
| `auditor-detail` | The own-batch path failed the expected 403 check. The custom assertion message printed only the path, not the status. |
| `csv-currency` | EUR instead of USD at byte offset 108. |
| `pending-refund` | With booking stopped and 300 of 500 reserved, another 201 got 202 instead of 409. |
| `key-case-sensitive` | Changing key case created another owner (202) instead of replaying (200). |
| `migration-lost-reservation` | Replaying the pending refund after upgrade returned 409 instead of 200. |

The maintained migration case stopped **before** its over-refund check. The
separate fault author's witness showed the additional consequence: excess
credit was accepted after upgrade, but not on fresh stores. Likewise, the
maintained key case failed on HTTP before reaching CSV; the independent
witness exercised CSV. Don't credit checks the failed test never reached.
The line numbers in `grading.json` identify the outer test frame. The last
three rows above failed inside shared status checks in `test_refunds.py`.

All 14 final cases passed locally (57.59 s), with two workers (30.11 s) and
in local reverse order (57.30 s). The previews matched execution and the
reverse plan was the exact inverse. All 66 final supervised commands (30 exact
runs plus three full runs, each with a preview) had unchanged inputs and clean
process and temporary-state audits. No teardown failures or timeouts counted as
assertions. These are individual command observations on one Linux machine,
not authoring-time measurements or general rates. Coordinated clients don't
prove simultaneous database execution; a final ledger doesn't count worker
invocations. The inherited in-flight interruption test retains its original
source-informed synchronization limits.

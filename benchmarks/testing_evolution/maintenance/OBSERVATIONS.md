# Maintenance and reachability observations

The product releases were frozen separately from the consumer edits. For each
step the preceding suite ran unchanged on the new app before the consumer was
adapted. This is a longitudinal maintenance exercise, not blind authoring; the
original settlement faults were already public. The new faults and separate
reachability witness did not use the maintenance suite or its results. This
record does not grade the maintained suite against the faults.

## Release and maintenance history

| Step | Product contract | App +/− | Suite +/− | Edited / new / untouched selectors |
| --- | --- | ---: | ---: | ---: |
| v0 | Original app and archived cleanup-patched combined suite | — | — | 8 baseline |
| v1 | Both auditors can read their own account and ledger, not private detail, receipts, exports or submissions. The detail denial precedes ID lookup; legacy roles are unchanged. | 12/5 | 57/0 | 0 / 1 / 8 |
| v2 | New export CSV records end in a sixth `currency` field, `USD`, with LF unchanged. Ledger JSON does not change; old export files are not proactively rewritten. | 4/3 | 11/11 | 4 / 0 / 5 |
| v3 | Writer refunds name an own booked positive posting by one-based position and a positive integer amount. Accepting a negative batch reserves room immediately, even before booking, without rewriting the source. Same-operation replay precedes remaining-room checks; insufficient room does not claim a key. HTTP, CSV and refunds share a key namespace. | 158/28 | 171/2 | 0 / 2 / 9 |
| v4 | Key identity folds ASCII case per tenant and across operations, without changing ordered request equality. Owners keep first spelling; receipts keep input spelling. Existing keys must already be unique under the new rule. | 9/3 | 91/0 | 0 / 2 / 11 |
| v5 | Refactor dispatch and report publication behind unchanged external contracts: same queues, real nested report subprocess, CLI, report paths and bytes. | 135/108 | 0/0 | 0 / 0 / 13 |
| v6 | Offline `init` replaces v5's stored JSON amount lists with ordered relational batch lines in one transaction. Repeated `init` is safe; leave existing accounts, reservations, receipts, ledger and reports intact. Rolling upgrades and in-place downgrade are unsupported. | 112/34 | 136/3 | 0 / 1 / 13 |

Line counts include new files and blank lines in the archived deltas. Untouched
refers to case-body source, not shared support. v2 changed only literal byte
expectations in four cases. v3 extended the JSON POST helper (+11/−2) and
added two refund cases (+160). v6 allowed the fixture to open a sibling app
(+5/−3) and added one migration case (+131). Neither adaptation renamed or
removed existing selectors.

### Frozen before and after results

P/F counts passing bodies and `AssertionFailure` results. Before runs used the
preceding suite with the indicated app; matching runs used that step's suite.
All rows below used two Snektest workers. Strict ty and collection passed even
for the red before and previous-release controls.

| App | Before P/F | What the before run showed | Matching full P/F | Matching changed/new selectors P/F |
| --- | ---: | --- | ---: | ---: |
| v0 | — | Baseline | 8/0 | — |
| v1 | 8/0 | No auditor calls | 9/0 | 1/0 |
| v2 | 5/4 | Four CSV byte assertions failed in normal, retry and cold recovery paths; first difference was comma rather than LF at byte offset 53 | 9/0 | 4/0 |
| v3 | 9/0 | No refund calls | 11/0 | 2/0 |
| v4 | 11/0 | No keys differing only by case | 13/0 | 2/0 |
| v5 | 13/0 | Desired unchanged behavior, including the nested export and interruption/recovery | 13/0 | — |
| v6 | 13/0 | Fresh stores only; no old-state upgrade | 14/0 | 1/0 |

Final v6 local reverse preview reversed the worker plan exactly, and all 14
cases passed. The 24 strict-ty/preview/run groups (48 supervised commands) had
clean descendant drains, unchanged inputs including the sibling v5 source, no
teardown/background diagnostics, and no remaining command workspaces.

The new selector(s) on the older app also gave useful contrasts: v1/v0 had one
red at the auditor account read; v2/v1 had four reds at the missing sixth CSV
field; v3/v2 had two refund endpoint reds (404 in place of 202 or 409); v4/v3
had two wrong replay statuses (202 and 409 instead of 200). Here the notation
is **suite/app**. The v6/v5 migration selector passed: v5 restarted on its own
unchanged format can preserve the same public behavior. That control exposes
an intentional limit, not a missing assertion about a public contract.

The new migration case starts actual v5 processes and makes a used store with
exported source and booked refund, a pending refund, a pending ordered CSV
batch, and two receipts. It stops services before switching app code and runs
`init` twice offline. It compares existing reports and mtimes, full HTTP
metadata, receipts, account and ledger; verifies replays and reordered
conflicts; checks that booked and pending reservations both restrict a new
refund **before** restarting booking; then reconciles, posts further work and
checks ledger and balance. It does not read SQL. Separately, product smoke
checks inspected the physical migration and saw rollback on a malformed copy;
those are product-side observations, not assertions in the consumer.

## Independent v6 reachability

Three semantic ports preserve the old fault's meaning through refactors:
`reader-status` denies the explicit reader role on batch status, `order-replay`
sorts relational amounts for comparison, and `live-balance` reads today's
balance only in the new renderer. The original patches for `cursor-gap`,
`file-retry`, `presence-repair`, `skip-booked`, `trim-drop`, and `unpaired-move`
reconstruct the frozen v6 variants unchanged at zero fuzz. The historical
[manifest](../../settlement/faults/manifest.json) explains their triggers.
All 14 variants were reconstructed and compiled; the eight not listed below
were not run by the v6 reachability author.

The six paired witnesses below used exact selectors in `test_controls.py` and
the local Snektest runner. Each healthy selector passed; each changed selector
raised one `AssertionFailure` at the named public distinction. The six healthy
selectors also passed together. `live-balance` is the stage-5 renderer control,
not an extra fifteenth fault.

| Fault | Witness function | Healthy → changed observation |
| --- | --- | --- |
| `auditor-detail` | `test_auditor_cannot_read_own_batch_detail` | Known own batch: auditor gets 403 → 200 with metadata. Account/ledger reads and export denial already worked. |
| `csv-currency` | `test_export_contains_usd_without_changing_ledger_fields` | USD → EUR on the downloaded row, after checking header, other fields, LF and ledger invariants. |
| `pending-refund` | `test_pending_refund_reserves_before_booking_restarts` | After 350 of 500 cents reserved with booking stopped, 151 cents receives 409 without `Location` → 202 with a new owner. Healthy allows exactly 150 next on the rejected key. |
| `key-case-sensitive` | `test_csv_replay_folds_existing_http_owner_key` | A `daily-1` CSV drop matching `Daily-1` over HTTP gets a replay receipt with the same owner → accepted receipt with a different owner. |
| `live-balance` | `test_delayed_report_retains_historical_balance` | Delayed export after both bookings records 10 and 6 → 14 and 14 (the account's current balance). |
| `migration-lost-reservation` | `test_v5_upgrade_keeps_existing_pending_refund_reservation` | On a genuine v5 state root after offline upgrade and repeat init, a request for 151 cents with only 150 remaining receives 409 → 202 with a new owner. The prior receipt, report, history and pending batch still matched. |

The last mutant passed the same pending-reservation witness on a fresh v6 store.
Only the real upgrade exercises the deleted reservation. The witnesses did not
query private business data. All 15 supervised reachability commands completed
with unchanged inputs, clean descendant drain and removed command workspaces.
These are evidence of reachability at the listed boundaries, not evidence that
the separate maintained suite detects every fault.

## Limits

The archived in-flight case uses an owned SQLite writer lock and procfs for a
bounded timing gate, not application rows as an oracle. It is sensitive to
scheduling; missing a readiness window is not a detection of a business fault.
The refund race tests a reachable one-winner outcome, not all schedules or
proof that the transactions overlap. A repeated dispatch with one resulting
posting does not imply exactly-once task execution. This is one synthetic
history on Linux, not a portability or performance benchmark, an exhaustive
migration/failure matrix, or a measure of human maintenance time. Green under
strict ty establishes no wire-format or business guarantee by itself.

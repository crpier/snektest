# What the settlement study established

The public Snektest interface was sufficient to test this single-host synthetic
application without modifying it. Most of the work was owning and observing real
resources: each case rebuilt private state and services; it did not assume a
fresh interpreter. See the [separate isolation matrix](../isolation/README.md)
for what a runner can and cannot isolate by itself.

## Independent first suite (historical)

Six selectors passed on the reference. On nine single-fault copies, two fault
runs produced direct assertion failures; three produced late assertion failures
backed by independent service observations; one had errors only; three passed.
Each nonzero result reproduced with an exact selector and a passing healthy
control. This is not a general defect detection rate.

| Fault | First suite | Post-hoc check and observed fault |
| --- | --- | --- |
| `reader-status` | Error only: the read helper raised `RuntimeError` on HTTP 403 (all six cases). | Assert the own-reader response before decoding; expected 200, got 403. |
| `order-replay` | Direct: competing requests had too many replays. | Four requests should yield one acceptance, one matching replay and two conflicts; got one acceptance and three replays. |
| `cursor-gap` | Green: no second page. | The first page ended at sequence 100, but the next cursor was 101. |
| `live-balance` | Direct: historical CSV disagreed with the worked example. | The first row should have balance 600 cents; it showed the later balance 430. |
| `file-retry` | Late: no retry appeared in seven seconds. The worker log showed a terminal `IsADirectoryError`; the test's diagnostic clipped that line. | Classify the first worker outcome; it was terminal error, not retry. The healthy case removes the obstacle and observes export with no new dispatch. |
| `unpaired-move` | Green: renames started inside the watch. | The earlier outside-to-inside move still gave 404 after a later event on the same watch had completed. |
| `trim-drop` | Green: no whitespace-padded integer. | A completed scan accepted the padded token; healthy rejects it and leaves the key free for a valid drop. |
| `skip-booked` | Late: a booked batch never exported. Reconcile reported one of two required dispatches and the other batch completed. | Assert dispatch before waiting; one instead of two in the queued case, zero instead of one in the independent in-flight case. |
| `presence-repair` | Late: the corrupt report stayed at HTTP 503; reconcile had already reported zero dispatches versus one on reference. | Damage one missing and one corrupt report; dispatch was one rather than two. The healthy case checks the restored historical bytes. |

The first suite's historical supervisor measured 23.96 s local, 13.19 s with
two workers and 22.29 s reversed locally (six passes each). The original
24 execution commands (three healthy full, nine full faults, twelve exact
confirmations) covered 84 case occurrences; plus one collection preview.
No changed inputs, teardown failures, outer timeouts or children surviving
cleanup grace. Separate private witnesses established each fault's
reachability on the frozen application; they are not results of this suite.

Cost: 850 physical application Python lines, **zero** changed to run consumer
tests; 430 scenario lines (387 inside cases), 300 support lines and one package
initializer line. The first local suite started 41 direct children; nested
report subprocesses are not counted. The supervisor is not consumer support.

## Post-hoc suite and in-flight follow-up (historical)

The strengthened seven-case suite checks the first established fact rather
than waiting only for the hoped-for final effect. All nine targeted exact
selectors passed on the reference and failed by assertion against the matching
fault. The extra pagination check, outside-watch move and padded-token case
were added **after** fault disclosure. This is not nine independent discoveries.

The combined suite adds the in-flight case. It passed strict ty; all eight
cases passed locally (32.26 s), locally reversed (32.35 s), and with two
workers (18.92 s), one observation per condition. All nine full combined fault
runs with two workers reported a direct assertion at the intended selector.
The reader-status change also gave seven secondary errors from other scenarios
using the same route; those aren't independent discoveries. All 13 previews
and runs preserved the inputs and expected ordering; none timed out, required
forced descendant cleanup, left children, or reported teardown failures.

Combined: 556 scenario lines, 170 in-flight lines, 302 support lines and one
package initializer line (1,029 physical lines). The combined local run
started 55 direct children, not counting nested report processes. Repeated
setup buys independence at a cost. Don't present these figures as a typical
test/application ratio or compare mismatched case counts as a speedup.

### In-flight evidence chain

1. Submit one batch; observe it booked, exactly two ledger rows, export HTTP
   409, and no final CSV. Stop the booking worker after its logged enqueue.
2. Acquire `BEGIN IMMEDIATE` on the private SQLite WAL database before starting
   the exporter. Readers are unaffected. In this application the worker runs
   and checks the report child **before** its write attempt and before
   publication. The test only acquires and rolls back a lock.
3. See the real report child's command for the exact batch in Linux procfs.
   Wait until that child is gone and the worker has the DB open again. Check
   exactly one export task receipt in the log. This is stronger than observing
   a live worker or a queued message.
4. SIGKILL and reap the owned exporter with the lock still held. The send
   deadline is 2.5 seconds from before worker launch; reap must precede the
   configured SQLite 3-second busy timeout. The deadline bounds the gate; it
   is not evidence that the worker reached it. The batch is still booked, its
   CSV is absent and the ledger is unchanged.
5. Replace the nonpersistent broker; run reconcile twice. Each run must report
   one dispatch **before** a replacement exporter starts. On healthy, both
   jobs succeed, there is one visible CSV with exact historical balances, and
   the two original postings still total 380 cents. The fault reports zero
   dispatches and fails immediately at the first reconcile assertion.

This tests active interruption before publication, not termination while the
report child is live, mid-commit recovery, exactly one report invocation,
automatic transport redelivery, or power-loss durability. The other crash
scenario kills an OS-stopped exporter with queued work. The observer depends
on this app's log/procfs visibility, SQLite WAL/lock placement, and scheduling;
it can miss the short-lived child under load. A miss is a progress failure,
not proof of the fault (the replay checks the assertion's line). The retry
scenario covers one filesystem publication error. No cron daemon is used, no
external service is contacted, and port reservation has a small bind race.
These are local results, not release gates.

## Archived observations and replay validation

[`evidence/historical.json`](evidence/historical.json) records relative selector
orders, child exits, pass counts, non-passing type/site, and individual command
wall times. It groups the independent full and exact measurements separately
from the combined full and exact follow-up. Combined exact rows come from the
seven-case exact contrasts and the separate in-flight exact contrast (the
selected source lines are identical in the combined suite). All historical
runs used CPython 3.15.0, installed Snektest 0.17.1.dev0, and Redis 7.4.12.

[`evidence/portable.json`](evidence/portable.json) records fresh validation of
the portable launcher, not another blind measurement. Its provenance contains
the tested wheel and Redis SHA-256 values. It includes 49 body runs: healthy
full local and worker runs of both suites; the combined reverse control; full
and exact contrasts for representative faults in both modes; and all ten
combined exact pairs (nine faults, two targets for `skip-booked`) with workers.
All matched their archived outcomes, including the first-suite green
`cursor-gap` and late `file-retry` classifications. Both copied suites passed strict ty 1.4.0
using their frozen configuration (`all = "error"`, strict equality and strict
generic narrowing). Every recorded body run had a matching collect-only
preview. Clean audits checked unchanged inputs, no background or teardown
problems, no forced descendant cleanup, a fully reaped tree and removed case
state. A tampered copied source was rejected before service launch. Separately,
TERM after real HTTP readiness during a worker run reported interruption and
removed the private lab after descendant cleanup. Timings are illustrative;
the replay does not compare timing thresholds. The 0.17.0 wheel and other
machines were not exercised in this portable check.

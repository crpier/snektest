# Study protocol

The historical study asked whether an ordinary Snektest consumer can exercise
seven agreed seams against a separately built application, without changing
that application or hosting Flask/Celery inside Snektest. It also measured the
cost in test and support code, operations, and time. A
[separate study](../isolation/README.md) addressed what escapes between cases.
This synthetic application has deliberately convenient boundaries: a
private state directory, command-line operations, and distinct worker queues.
These are not typicality, reliability, or performance claims.

## Freeze and separate the inputs

1. Freeze the application source and contract before the test and fault
   assignments. The first consumer got the external contract, not the
   implementation or faults. Fault authors got the app source, not consumer
   assertions. This was procedural separation, not a sandbox or statistical
   sample. Each fault is one independently changed application, never a stack
   of patches.
2. Freeze the first suite before grading. Run the exact suite against the
   reference and all faults. Check strict typing, exact selection, completion,
   order, teardown and resource cleanup. Use fresh private processes and state
   for each control. Preserve green, red, error, and timed-out runs, not just
   detections. Do not retry to obtain a preferred outcome.
3. Independently validate the planned faults with separately authored witness
   cases. That establishes reachability, not that the first suite found a
   defect. The nine reaches were observed before grading and are described in
   `faults/manifest.json`; their authoring scratch and harness are not needed to
   replay the consumer benchmark.
4. After grading, use the named defects and their first visible consequences
   to strengthen the same consumer scenarios. Keep this follow-up separate
   and never revise the first score. Add the separate in-flight test to the
   strengthened suite, not to the original.

## Classification and evidence

A meaningful assertion on the corresponding healthy/fault exact-selector
pair, with no infrastructure or cleanup failure, establishes a replayable
check. An assertion that only exhausts a polling window does not by itself
show a specific defect. Count it as **late with evidence** only when logs or
another independent progress observation establish the corresponding terminal
or missing transition. Record early direct checks, late checks, unrelated
errors, and green survivors separately. A collection failure, missing result,
fixture error, process loss, or timeout is not a detection. If one shared
route fails, collateral errors are not independent discoveries.

Separate acceptance from booking, dispatch from retry, report execution from
publication, and eventual recovery from the correctness of what recovered.
A queued kill is not an interrupted in-flight task. A repeated dispatch is not
proof of broker redelivery. A periodic command run is not proof of cron
behavior. The consumer uses HTTP, logs and final files for business
observations. The targeted in-flight scenario uses a real SQLite writer lock
for timing only and never queries or modifies application rows.

Count physical lines in the application, cases and fixture/process support
separately. The replay launcher, standalone study supervisor and historical
witness code are not consumer tests. Wall times are leader times from
individual runs, not controlled throughput comparisons or CI time budgets.

## Portable replay versus measurement

The original app's Python files and both original suite bodies are verified
against frozen hashes. The original source SHA list for the first suite and the
original application contract digest in `faults/manifest.json` include
path-bound READMEs; the first README is omitted and the app contract has a
portable setup section. The replay-only suite patch is applied after verifying
both archived suites. The replay reconstructs each fault and verifies that
only its recorded source file changed. It checks ordered collections and
outcomes against a normalized record, including assertion locations. It does
not rerun the model authoring exercise or historical witness checks, or claim
that the replay launcher and a new environment recreate historical timings.

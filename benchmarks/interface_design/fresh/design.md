# Fresh checkpoint comparison — locked before dispatch

Question: When only given contracts and an unrelated single-step example,
do authors discover schedules that expose concurrency defects? Does a
task-bound checkpoint improve on the event-based behavioral assertion?
All subjects offer the same optional synchronous check callback.

Three arms: stock asyncio TaskGroup example, previous behavioral helper
with event, task-bound factory with fresh event per check. Same base guide,
same paused printer problem. No worked cancellation, contention, or retry
schedule. The contract, not the guide, identifies applicable behavior.
This compares guidance + API packages, not implementation details in isolation.

Two new subjects × three models × two independent repetitions × three arms
= 36 fresh sessions. Shuffle matched blocks and arms with seed 61483, run
whole blocks in batches, medium thinking, same tools, two checks at most,
no coordinator retries. Preserve failures, attempts, and final sources.
Fresh reviewers get named public interfaces but no model labels, assignments,
hypotheses, prompts, outcomes or faults. Keep randomized keys separate.

Primary: number of independently witnessed faults per suite (0–4) using the
previous asyncio scoring rule. Require two complete green reference runs
with the same ordered set of at least two unique selectors; every selector
must pass alone. Invalid suites score zero; typing is separate. Run each
selector separately against each single defect until one both executes
the change and fails by Snektest assertion or a nonempty all-Snektest-
assertion group. No credit for incidental errors, timeouts, teardown alone,
or merely reaching the code. Require green strict-ty positive controls
with isolated detections against all defects before authoring.

Frozen faults (oracles.json): partial funding admits too soon, cancelled
spend mints credit, queued spend returns a correct receipt without debiting,
two simultaneous spenders reuse funds; inclusive cursor, cross-topic wake
leaks another value, cancellation drops existing topic, second reader on
the same update receives corrupted text.

Secondary: first check (ty + run), final typing, helper import, median
lines, full catches, faults reached, reached but green vs incidental
errors, and matched score differences. Compare Fresh with each comparator
by exact two-sided sign test dropping ties. Exploratory, unadjusted;
do not treat individual mutations or repeated model outputs as independent
replications of human subjects. Check replay drift. Review qualitative
evidence of stale or misattributed checks separately from detection.

# ticker — async review

## Set 1 — A and D (tie)

Both establish fresh `attempted` checkpoints before asserting pending state, verify cancellation propagation through the managed helper, and check subsequent admissions at ticks 1 and 2. The second post-cancellation waiter catches a limiter that admits the successor correctly but fails to consume its permit. Both also verify repeated blocking after idle advances.

- **A:** `still_blocked(until=limiter.attempted)` reuses an already-set event. It provides no independent evidence of continued blocking.
- **D:** Repeating `assert_pending()` without an intervening meaningful checkpoint adds nothing; `assert_false(False)` is vacuous.
- **C:** The timeout scope does not own its manually created tasks. An exception while awaiting a checkpoint can leave a contender running.
- **B:** Explicit cleanup is preferable to C’s, but its final `gather` has no deadline.

## Set 2 — B and D (tie)

**B** checks the full idle sequence through ticks 3, 4 and 5, plus cancellation, successor admission and renewed blocking. **D** independently exercises initial-credit exhaustion and ordinary re-blocking, and manages even immediately successful acquisitions. Both establish fresh checkpoints and use a cancellation assertion that requires the task actually to finish cancelled.

**A** is also strong: its `TaskGroup` provides structured ownership, and awaiting the cancelled task checks propagation rather than merely requesting cancellation.

**C** stops the cancellation scenario after admission at tick 1. A cancellation-specific defect leaving an extra credit after that admission could escape detection.

## Set 3 — B and D (tie)

**B** uniquely queues two contenders before advancing. Checking one completed task, one pending task, and results of 1 then 2 targets accidental multiple admission under contention without imposing an unspecified FIFO policy. Its `TaskGroup` owns both contenders.

**D** provides stronger cancellation-specific follow-through: fresh pending checks and exact admissions at ticks 1 and 2, alongside repeated idle-credit consumption and re-blocking through tick 5.

**A and C** stop after the first post-cancellation success. C’s repeated `attempted.is_set()` after cancellation establishes neither fresh activity nor cancellation propagation; the managed `cancel()` supplies the latter.

**Shared limitation:** No suite cancels one waiter while another is already queued. That leaves cancellation-induced disruption of an existing waiter untested.

**Interface suggestion:** Document that `still_blocked(until=...)` requires a newly arranged checkpoint, with an example demonstrating why reusing a sticky, already-set event provides no additional evidence.

## Key (withheld until after review)

- 1A: luna behavior
- 1B: luna baseline
- 1C: luna example
- 1D: luna managed
- 2A: terra example
- 2B: terra behavior
- 2C: terra baseline
- 2D: terra managed
- 3A: sol baseline
- 3B: sol example
- 3C: sol managed
- 3D: sol behavior

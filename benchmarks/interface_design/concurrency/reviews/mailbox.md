# mailbox — async review

### Set 1 — D strongest, A close

D clears the sticky event before each contender, observes admission attempts, and explicitly checks pending state. The supplied `cancel()` verifies both that cancellation was requested successfully and that the task ended cancelled. The replacement must remain pending, complete after the original is taken, and deliver the exact expected value. The final `"next"` round-trip additionally catches leftover publications and a slot that fails to become reusable.

A provides similarly strong behavioral coverage with structured task ownership. B and C check for an extra message through a started consumer, but neither establishes that another production cycle succeeds. C’s cleanup also retrieves and discards unexpected task exceptions rather than propagating them.

### Set 2 — D strongest

D exercises both cancellation recovery and ordinary producer progress. It uses fresh admission checkpoints, verifies cancellation propagation through the helper, checks successful producer results and exact FIFO values, and probes for residual messages in both tests.

A’s final `empty.assert_pending()` is weak: entering `test_task` creates the consumer without necessarily giving it an opportunity to execute. The assertion can pass even with an extra message waiting, and immediate cancellation can prevent discovery.

B’s scheduled callback gives its consumer an execution opportunity but is less directly tied to consumer progress than an explicit checkpoint. C owns its tasks through `finally` blocks, but its unbounded cleanup gathers can hang if cancellation is resisted. D’s timeout-based emptiness checks also have a limitation: an operation raising `TimeoutError` itself could satisfy them.

### Set 3 — D strongest, B close

D preserves the crucial sequence within one mailbox: observe the blocked contender, require cancellation to propagate, observe the blocked replacement while the original remains present, then verify completion and both values. `TaskGroup` provides structured ownership. B covers the same behavior, although its extra scheduling yields are not semantic checkpoints and its cleanup gathers are unbounded.

A’s initial blocked assertions are meaningful, but both `still_blocked` calls reuse an already-set event and therefore establish no later checkpoint. Its direct mailbox reads also lack local deadlines.

C misses the central regression: it removes the original **before** launching the replacement. Its separate ordinary-blocking test cannot detect cancellation incorrectly granting an additional slot.

None of Set 3 explicitly rules out a trailing duplicate publication.

**Interface suggestion:** Document that `still_blocked(until=...)` requires a newly arranged checkpoint, with an example contrasting a fresh event against reusing an already-set sticky event.

## Key (withheld until after review)

- 1A: sol example
- 1B: sol behavior
- 1C: sol baseline
- 1D: sol managed
- 2A: terra managed
- 2B: terra example
- 2C: terra baseline
- 2D: terra behavior
- 3A: luna behavior
- 3B: luna baseline
- 3C: luna managed
- 3D: luna example

# pool classic — paired review

### Pair 1 — A

Both verify cancellation raises `CancelledError`, release the original lease, reacquire within a deadline, and assert fresh identity. Neither directly checks that cancellation leaves the slot occupied before release. A’s subsequent foreign-release test might expose a leaked permit, but only through shared state.

After rejection, both check `ValueError` and its exact message. A additionally observes a blocked contender and returns the original through teardown. B verifies `close()` rejects an outstanding lease, then releases and reacquires a fresh connection. B detects broken reuse that A’s rejection test misses, but could accept an extra permit while the original remains active. A directly tests preserved exclusivity.

### Pair 2 — A

A verifies cancellation, bounded fresh reuse, and blocked acquisition after rejection. Its final `connection is lease[0]` merely compares unchanged local references; teardown actually tests whether the original remains releasable. Its first test never asserts the contender remains pending, and its first two tests bypass the lease fixture, risking leaks on failure.

B is syntactically valid but unusable as submitted: after awaiting cancellation, `assert_true(not contender.done())` necessarily fails. Its separate cancellation test checks fresh reuse without a deadline. Its rejection test checks the exact message, blocking, cancellation, and original release through teardown. Neither independently rules out an extra permit immediately after cancellation.

### Pair 3 — Tie

Both establish that after cancellation a successor remains blocked until the original is released, then completes with fresh identity. Both likewise verify exact rejection text, continued blocking, successful original release, and eventual contender completion. Neither explicitly checks fresh identity in the rejection case.

A additionally requires exactly `ValueError`, checks cancellation acceptance, and verifies freshness in ordinary handoff. B accepts `ValueError` subclasses and checks cancellation through the completed task’s `result()`. These differences do not materially distinguish the post-event lease guarantees.

**General observation:** Successful reacquisition proves availability, not preserved exclusivity; test both sides of the release boundary.

## Key (withheld until after review)

- 1A: terra-standard
- 1B: terra-behavior
- 2A: luna-behavior
- 2B: luna-standard
- 3A: sol-standard
- 3B: sol-behavior

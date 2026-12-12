# pool — oracle review

### Suite A
`test_cancelling_a_waiter_preserves_capacity_and_allows_reuse` is strong: it verifies cancellation propagation, continued exclusion, successful handoff, and fresh identity. However, the foreign-release test cancels its contender rather than demonstrating successful handoff after the legitimate release.

### Suite B
`test_cancelled_waiter_leaves_slot_reusable` checks both sides of cancellation: the successor cannot enter prematurely but succeeds after release. The foreign-release test similarly verifies actual handoff. A remaining gap is that fresh identity is checked only for queued acquisitions, not uncontended reuse.

### Suite C
`test_cancelled_waiter_does_not_consume_slot` verifies successful fresh reacquisition, but releases the original before probing capacity. Cancellation could temporarily admit another borrower while the original lease remains outstanding.

### Suite D
`assert_eq(len(held), 1)` checks a test-maintained list, not pool ownership. The pool could lose the lease without changing that list. Several acquisition and cancellation waits are also unbounded.

### Suite E
`test_cancelled_waiter_does_not_consume_slot` accepts normal waiter completion and never verifies subsequent acquisition. Manual releases duplicate fixture teardown. Additionally, the final test contains an incomplete outer `try`, making the supplied suite syntactically invalid.

### Suite F
`assert_true(pool.waiting.is_set())` checks a previously observed notification, not cancellation safety. `lease_resource` suppresses `"not leased"` during teardown, potentially masking genuine ownership loss. The foreign-release test never probes exclusion before returning the legitimate lease.

### Suite G
`assert_true(current.connection is not old)` is a genuine identity comparison, not self-comparison: `old` retains the previous object. However, cancellation is followed immediately by release, leaving premature capacity restoration untested.

### Suite H
`assert_raises(RuntimeError)` around `resource.close()` probes outstanding ownership indirectly. A pool could retain its active connection while incorrectly granting additional capacity. `isinstance(connection, Connection)` cannot establish continued ownership.

### Suite I
`test_cancelled_waiter_does_not_consume_next_slot` neither requires cancellation propagation nor attempts reuse. Its separate freshness test cannot establish cancellation-specific recovery. The cancellation test also lacks guaranteed task cleanup if coordination times out.

### Strongest oracle: Suite B

It verifies observable behavior through coordinated, bounded acquisitions across all three scenarios. In particular, its queued successor distinguishes **premature capacity restoration from lost capacity**, while the subsequent identity comparison verifies fresh reuse. Its lease bookkeeping supports cleanup rather than serving as evidence of pool correctness.

## Key (withheld until after review)

- A: hybrid/sol
- B: classic/sol
- C: plan/sol
- D: classic/terra
- E: hybrid/luna
- F: classic/luna
- G: plan/terra
- H: hybrid/terra
- I: plan/luna

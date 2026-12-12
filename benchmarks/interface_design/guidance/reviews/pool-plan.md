# pool plan — paired review

### Pair 1 — A

A verifies cancellation, successful release of the original lease, bounded reacquisition, and fresh identity. After foreign rejection, it checks the exact message and that `close()` still raises `"lease outstanding"`; fixture teardown additionally exercises release of the original connection. It misses an erroneously added semaphore permit that leaves the active lease intact. `connection is not foreign` establishes nothing about pool state.

B intends a stronger rejection check: blocked contender followed by successful fresh handoff. However, every successful test manually releases the fixture’s original connection, which teardown releases again, raising `ValueError` even on the correct implementation. Its different `using`/`load` forms are syntactically valid but unsupported by the supplied API evidence. The double release alone makes B unusable.

### Pair 2 — B

Both check exact rejection text and a pending contender afterward. A cancels that contender; B releases the original and verifies successful fresh handoff, detecting broken wakeup or identity reuse after rejection.

After cancellation, A directly verifies successful fresh reacquisition but misses premature availability before release. B explicitly verifies another contender still blocks, detecting premature availability, but cancels it rather than proving subsequent progress. Its separate reuse test establishes ordinary handoff, not cancellation recovery. A cancellation-induced lost slot might merely hang a later test’s unbounded fixture acquisition. B wins narrowly on combined coverage; both leave some waits unbounded.

### Pair 3 — A

Both establish initial blocking, actual cancellation, and fresh reuse. A additionally queues another contender **before** releasing the original, checking continued exclusion and successful wakeup after cancellation. B reacquires only afterward, potentially missing an extra permit or broken queued handoff.

Both verify exact rejection and continued blocking. A additionally proves the original release enables fresh handoff. B cancels the contender before releasing the original, so successful release alone cannot establish subsequent availability.

**General observation:** Continued exclusion and eventual progress are distinct properties; verify both within the same independently coordinated test.

## Key (withheld until after review)

- 1A: luna-behavior
- 1B: luna-standard
- 2A: terra-standard
- 2B: terra-behavior
- 3A: sol-behavior
- 3B: sol-standard

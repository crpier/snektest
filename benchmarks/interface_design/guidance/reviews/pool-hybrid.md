# pool hybrid — paired review

### Pair 1 — B

Both check that a contender remains pending after `waiting` is signalled and that foreign release raises `ValueError` with exactly `"not leased"`.

- **A** verifies cancellation and that `close()` still reports `"lease outstanding"`. That establishes an outstanding lease, not its identity; fixture teardown additionally exercises release of the original. `isinstance(connection, Connection)` establishes nothing about pool ownership. Its separate reuse test checks ordinary identity renewal, not renewal relative to the cancelled scenario’s original lease.
- **B** releases the original after cancellation, bounds reacquisition, and checks `replacement is not original`. After rejection, it also verifies the blocked contender succeeds with fresh identity upon genuine release. Neither directly checks for an extra permit immediately after cancellation; subsequent shared-pool tests might expose one incidentally. B’s initial fixture acquisition is unbounded.

### Pair 2 — Tie (both unusable)

- **A** has unindented bodies following every `async with`; it cannot parse and detects nothing. Even correcting indentation leaves duplicate releases. Reopening also adds an extra permit.
- **B** parses, but every successful body releases the fixture’s original connection, and teardown unconditionally releases it again, raising `"not leased"` against the supplied implementation. Its intended checks are stronger than A’s executable checks: bounded post-cancellation reuse, fresh identity, and outstanding-lease diagnostics after rejection. Nevertheless, it cannot establish a passing baseline. Neither `close()` rejecting an outstanding lease nor subsequent successful acquisition excludes an erroneously added permit.

### Pair 3 — A

Both verify cancellation, then start another contender while the original remains held, establish blocking, release the original, and verify fresh reuse. Both repeat the blocking-to-success transition after foreign rejection.

- **A** additionally checks successor identity after rejection.
- **B** omits that identity check, so reuse of the original specifically after rejection escapes detection. It does check the exact exception class, unlike A’s exception matching.

**General observation:** A same-test sequence of rejection, continued exclusion, genuine release, and fresh acquisition provides stronger evidence than isolated exception or reuse assertions.

## Key (withheld until after review)

- 1A: terra-standard
- 1B: terra-behavior
- 2A: luna-standard
- 2B: luna-behavior
- 3A: sol-behavior
- 3B: sol-standard

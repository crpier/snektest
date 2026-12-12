# repo hybrid — paired review

### Pair 1 — B

A’s duplicate test passes `transaction` rather than `resource` to `create_user`. It therefore attempts `.create()` on the fixture callable, not the Store. Its intended checks of the exception message, original ID and subsequent write are unreachable. It also lacks an explicit exact-type assertion.

B checks `type(caught.exception) == Duplicate`, the exact message and continued lookup of the original ID. It detects loss or replacement of that mapping, but not a transaction that remains readable while rejecting subsequent inserts. Teardown rollback could expose a prematurely ended transaction, but not every form of corruption.

### Pair 2 — A

Both verify exact exception type and message, original-ID preservation immediately after rejection, a successful subsequent insert and lookup, and preservation of the original after that insert.

A additionally asserts `other != original` and looks up the new address in uppercase. It detects an implementation returning the same positive ID for both addresses even when both lookups agree with their respective creation results. B would accept that behavior. B’s repeated deletion adds useful coverage elsewhere, not stronger post-rejection checks.

Neither establishes that the original transaction remained uninterrupted if an implementation committed and silently started another transaction.

### Pair 3 — A

Both verify exact rejection, original-ID preservation, a subsequent distinct-ID insert, retrieval of that user and continued retrieval of the original.

A’s helper additionally establishes the original mapping **before** rejection. B checks only absence before creation; an implementation that makes the original retrievable only upon duplicate rejection could pass B’s duplicate test. A also verifies normalized lookup of the original after the subsequent write, whereas B repeats the canonical lookup.

Neither directly verifies that rollback removes the post-rejection writes. Reusing Alice across tests might expose leaked state, but that depends on execution order and cannot establish isolation when run alone.

**General observation:** Strong recovery checks establish state before rejection, exercise meaningful operations afterward, and verify preserved state without relying on another test.

## Key (withheld until after review)

- 1A: luna-behavior
- 1B: luna-standard
- 2A: terra-behavior
- 2B: terra-standard
- 3A: sol-behavior
- 3B: sol-standard

# repo plan — paired review

**Pair 1 — A.** Both verify the exact exception type and message, recover the original ID immediately after rejection, create and retrieve another user, then recheck the original. A additionally asserts `second != first`, detecting ID aliasing specifically after rejection. B checks positive IDs and performs a case-varied lookup, but its distinct-ID assertion belongs to a separate deletion transaction and cannot detect rejection-specific aliasing. A also checks that repeated deletion preserves the survivor.

**Pair 2 — Tie.** Both establish the same post-rejection sequence: exact `Duplicate` type and message, original ID preserved, second address initially absent, successful creation with a positive distinct ID, and both addresses resolving to their respective IDs afterward. Both detect lost originals, unusable writes, phantom second users and ID aliasing. Neither verifies that rollback actually undoes the post-rejection writes. A’s three-user deletion check is stronger against collateral deletion, but does not improve rejection coverage.

**Pair 3 — B, narrowly.** Both check the message and recover the original immediately after rejection. A explicitly checks the exact exception type and an unrelated missing address; B lacks an explicit exact-type check. A’s `created_id > original_id` detects non-increasing IDs but assumes an unnecessary ordering guarantee and accepts a fabricated larger ID without a persisted user. B actually retrieves `next@example.com` and compares its ID, detecting that failure. However, B does not require distinct IDs, and neither rechecks the original after the subsequent write. Separately, A tests whitespace normalization on lookup; B strips whitespace before calling `find`, so cannot establish that behavior.

**General observation:** All six use `finally` for rollback, which can expose a terminated transaction, but none independently detects a silent commit followed by a fresh transaction. Detection through overlapping addresses in later cases would depend on execution order and leaked state.

## Key (withheld until after review)

- 1A: terra-behavior
- 1B: terra-standard
- 2A: sol-standard
- 2B: sol-behavior
- 3A: luna-standard
- 3B: luna-behavior

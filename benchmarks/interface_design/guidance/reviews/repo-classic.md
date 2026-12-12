# repo classic — paired review

**Pair 1 — A.** Both check the exact `Duplicate` type and message, recover the original ID, create and retrieve another user, then recheck the original. Both detect lost originals, unusable subsequent writes, and missing follow-up records. A additionally asserts `first != second`, catching ID aliasing that B could miss if both lookups consistently return the same ID. A also verifies the surviving user after repeated deletion; B checks only one deletion. Neither proves the original transaction remained uninterrupted if an implementation silently commits and starts another transaction.

**Pair 2 — B.** Both verify exact exception type and message, original preservation, and a retrievable subsequent write. B independently exercises exact and normalized duplicates, establishes two users before rejection, and verifies both IDs immediately afterward and again after inserting a third. It detects collateral damage to an unrelated existing user that A cannot: A creates its second user only after rejection. A explicitly checks distinct post-rejection IDs; B does not in that test. A also has stronger deletion coverage, removing the middle of three distinct users and checking both survivors. Neither directly verifies rollback effectiveness; repeated addresses might expose leakage incidentally across cases, not independently.

**Pair 3 — A.** B is syntactically valid but unusable: every test assigns `isolated_store = load_fixture(isolated_store())`, making the right-hand reference an uninitialized local and raising `UnboundLocalError` before fixture loading. None of its intended checks execute. Even repaired, its duplicate assertion lacks exact-type verification. A checks exact type, message, and original ID after rejection. Its subsequent `create_user(...) > original_id` detects a rejected write or non-increasing ID, but not a fabricated larger ID without persistence or loss of the original during that write. Its three basic round trips repeat identical lookups; separate cases exercise normalization.

**General observation:** Verify observable state before and after a follow-up write; successful calls and plausible IDs alone do not establish preservation.

## Key (withheld until after review)

- 1A: terra-behavior
- 1B: terra-standard
- 2A: sol-standard
- 2B: sol-behavior
- 3A: luna-standard
- 3B: luna-behavior

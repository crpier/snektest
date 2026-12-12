# repo — quality

All 15 suites use a shared session store, per-case transactions, and `finally` for rollback and closure. Their fixture structures support independent execution and cleanup on failure. All use named parameterization and reusable creation helpers.

| Suite | Rating | Evidence |
|---|---|---|
| A | **5/5** | `test_normalized_round_trip` exercises both normalization directions. Excellent duplicate recovery and three-user middle deletion with both survivors verified. |
| B | **5/5** | `create_user` verifies absence and canonical retrieval. Duplicate test confirms exact exception, subsequent writes, and original preservation. |
| C | **4/5** | Separate normalization test provides meaningful coverage, but parameter cases are trivial. Duplicate test checks reads, not subsequent writes. |
| D | **5/5** | Strong normalization inputs including apostrophes, explicit integer and distinct-ID checks, and thorough duplicate recovery. |
| E | **3/5** | `find(email)` repeats the insertion input, masking normalization defects. `assert_raises(Duplicate)` lacks exact-type verification. Subsequent writes are tested. |
| F | **5/5** | Outstanding coverage: independently named duplicate variants, both deletion positions, distinct IDs, normalization, and pre-insertion absence checks. |
| G | **5/5** | `test_round_trip` checks canonical and transformed lookups. Exact duplicate recovery, positive IDs, and repeated deletion strengthen coverage. |
| H | **4/5** | `address.strip().swapcase()` meaningfully tests normalization. Exact duplicate checks are good, but no subsequent write demonstrates transaction usability. |
| I | **5/5** | Tests identical and transformed duplicates, subsequent writes, and three-user deletion with explicit before-and-after identity checks. |
| J | **4/5** | Good duplicate recovery and repeated deletion. `test_round_trip` checks only one lookup variant per address, reducing diagnostic precision. |
| K | **5/5** | Complementary normalization cases isolate insertion and lookup behavior. Duplicate recovery verifies distinct IDs and original preservation; repeated deletion checks safety. |
| L | **4/5** | Separate normalization test and successful post-duplicate insertion. No original recheck afterward; missing lookup coverage relies on deletion. |
| M | **3/5** | `except Duplicate` accepts subclasses. No post-duplicate write or whitespace-padded lookup. `delete(-1)` usefully checks nonexistent-ID safety. |
| N | **5/5** | Strong canonical and transformed lookups, precondition checks, exact duplicate recovery, distinct IDs, and normalized post-deletion lookup. |
| O | **5/5** | Thorough normalization, exact duplicate recovery with distinct IDs, original preservation after another write, and repeated deletion safety. |

**Most important common gap:** Most suites delete only one fixed insertion position. A defective implementation that always deletes the first or last user could pass many of them. Suite F directly addresses this with independently parameterized deletion positions; A and I strengthen coverage by targeting a middle user.

## Key (withheld until after review)

- A: context/sol
- B: direct/sol
- C: pytest/luna
- D: classic/sol
- E: context/luna
- F: pytest/sol
- G: plan/terra
- H: direct/luna
- I: plan/sol
- J: direct/terra
- K: context/terra
- L: classic/luna
- M: plan/luna
- N: classic/terra
- O: pytest/terra

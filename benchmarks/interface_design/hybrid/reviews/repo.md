# repo — oracle review

### Review by suite

| Suite | Meaningful check or surviving defect |
|---|---|
| **A** | `test_normalized_round_trip` checks independently specified canonical and noncanonical lookups against the returned ID. However, `test_delete_only_requested_user` always deletes the first user; deleting the oldest row regardless of the requested ID could pass. |
| **B** | `test_delete_removes_only_the_requested_user` verifies both users before deletion and the survivor afterward. It still misses an implementation that always deletes the oldest row. |
| **C** | `assert_eq(create_user(store, "other@example.com") > original_id, True)` assumes increasing IDs rather than verifying persistence. A write returning a larger ID without inserting anything could pass. No lookup exercises surrounding whitespace. |
| **D** | `test_create_and_find_round_trip` uses identical insertion and lookup strings in every parameter case. The separate normalization test helps, but `test_duplicate_preserves_original_and_transaction` never rechecks the original after the subsequent write; that write could overwrite it. |
| **E** | `test_delete_removes_only_the_requested_user` establishes three users, deletes the middle one, and verifies both neighbors by ID. The duplicate test independently exercises identical and differently formatted duplicates, then verifies both records after another write. |
| **F** | `test_duplicate_preserves_original_and_transaction` meaningfully verifies both identities after another write. Repeating `store.delete(first)` checks survivor preservation but never exercises selecting a nonfirst existing user. |
| **G** | `test_email_round_trip` generates a differently formatted lookup from an independently specified canonical address. This is input generation, not duplicating normalization logic. Deletion always targets the newest user, so always deleting the newest could pass. |
| **H** | `assert_true(other != original)` establishes distinct returned IDs, not continued existence of the original. The subsequent insertion could silently remove it. |
| **I** | `except Duplicate as exc` accepts subclasses, violating the exact-type requirement. No subsequent write establishes transaction usability, and no lookup tests whitespace trimming. |

**Shared limitation:** Checking a particular address is absent does not establish that the entire store is empty. The fixtures express rollback through `finally`, but these checks alone cannot prove complete isolation. Comparing `find()` with `create()`’s returned ID is a meaningful cross-operation observation, not self-comparison; checking ID positivity alone is weaker.

**Strongest oracle: E.** Its independently specified normalization expectations, two duplicate variants, post-error persistence checks, and middle-user deletion discriminate particularly well between correct behavior and plausible faulty implementations.

## Key (withheld until after review)

- A: classic/terra
- B: hybrid/sol
- C: hybrid/luna
- D: classic/luna
- E: plan/sol
- F: plan/terra
- G: classic/sol
- H: hybrid/terra
- I: plan/luna

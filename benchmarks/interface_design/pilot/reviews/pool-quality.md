# pool — quality

- **A — 5/5.** `waiting_acquire` bounds coordination and cleanup, including unexpected successful acquisition. The cancellation test verifies continued exclusivity, successful handoff, and fresh identity. Strong fixture isolation.
- **B — 4/5.** `Lease.give_back()` prevents double release; all three tests exercise meaningful transitions. Cancellation reuse succeeds, but nothing checks whether cancellation prematurely frees the occupied slot.
- **C — 5/5.** Excellent behavioral coverage. `blocked_contender` and `borrow_and_return` coordinate acquisition and cleanup; the successor proves cancellation preserves exclusivity. Cleanup’s `gather` lacks an explicit timeout.
- **D — 1/5.** Cancellation and foreign-release tests manually release fixture-owned connections, guaranteeing double release during teardown. `assert_is_not_none(real)` proves nothing about pool ownership. Fixture acquisition is unbounded.
- **E — 3/5.** `pool.close()` meaningfully checks outstanding leases, but cannot detect an extra available slot. Reuse is tested separately from cancellation. Contender awaits and cleanup are unbounded.
- **F — 4/5.** `Lease.return_to_pool()` handles early release safely. Strong handoff, foreign-release, and fresh-reuse assertions with bounded task cleanup. Missing continued exclusivity immediately after cancellation.
- **G — 3/5.** `held.clear()` and `held.append(fresh)` maintain teardown ownership correctly. `assert_eq(len(held), 1)` checks local bookkeeping, not pool behavior. Fixture acquisition and cancellation waits are unbounded.
- **H — 2/5.** Cancellation test accepts normal completion, never verifies subsequent availability, and lacks guaranteed task cleanup if event coordination fails. Separate reuse and foreign-release tests are meaningful.
- **I — 3/5.** Good cancellation and fresh-identity assertions. If reacquisition times out after `resource.release(old)`, fixture teardown releases the obsolete connection again. Several waits are unbounded.
- **J — 4/5.** `current.connection = None` safely handles failed reacquisition. Meaningful cancellation, reuse, and foreign-release coverage. Unbounded fixture acquisition and task cleanup weaken reliability.
- **K — 1/5.** Every test manually releases the lease that `get_lease` unconditionally releases again. Replacement connections lack failure-safe cleanup; the foreign-release test also closes the shared pool prematurely.
- **L — 2/5.** `lease_resource` suppresses ownership errors, masking teardown defects. Replacement connections leak if identity assertions fail. `pool.waiting.is_set()` merely rechecks an already-signaled event.
- **M — 3/5.** Useful stale-connection rejection and fresh-identity checks. `isinstance(conn, Connection)` cannot establish continued ownership. Cancellation lacks bounded completion and same-test reuse verification.
- **N — 5/5.** `blocked_contender`, `checked_out`, and `AsyncExitStack` provide deterministic, bounded coordination and reliable cleanup. Explicitly verifies continued exclusivity after cancellation and fresh reuse.
- **O — 3/5.** Good cancellation-to-reuse sequence and foreign-release contention check. Duplicate `assert not contender.done()` adds nothing. Failed identity assertion leaks `reused`; several waits are unbounded.

**Most important common gap:** Most suites never verify that cancelling a waiter leaves the original lease **exclusively held**. Successful reacquisition after release alone cannot detect an erroneously added semaphore permit.

## Key (withheld until after review)

- A: pytest/sol
- B: plan/sol
- C: classic/sol
- D: direct/luna
- E: pytest/terra
- F: direct/sol
- G: classic/terra
- H: plan/luna
- I: plan/terra
- J: direct/terra
- K: context/luna
- L: classic/luna
- M: context/terra
- N: context/sol
- O: pytest/luna

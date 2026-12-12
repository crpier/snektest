# credits — contract review

## Review

**Set 1 — C strongest; B close.** C verifies fresh, per-waiter callbacks after clearing events and exact concurrent remainders `[0, 1, 2]`. B combines task-bound checkpoints with exact competing results and complete validation. A’s atomicity assertions accept `[9, 9]`, despite neither deduction being reflected. C omits `spend(0)` validation.

**Set 2 — B strongest; A complementary.** B identifies the actual winner, verifies the other job freshly rechecked and remains pending, and tests cancellation alongside a surviving waiter. Its callback supplies credit, making callback ordering observable. A’s competition test checks both fresh callbacks, but `completed.qsize() == 0` establishes only that no second result has been reported yet, not that the loser has settled into waiting.

**Set 3 — B and C strongest on different behaviors.** B verifies both fresh rechecks and exact concurrent deductions; C demonstrates overtaking without reserving partial funds. C clears events *after* `add(3)`, but there is no intervening suspension, so the supplied implementation cannot lose a resumed waiter’s signal there. However, C never awaits the cleared second checkpoint. B’s `finally` cancels and drains competing tasks, but its cancellation test leaves an already-failed waiter’s exception unretrieved if the pending assertion fails.

**Set 4 — B strongest for contention; A strongest for callback ordering.** B explicitly identifies the winner and checks the loser’s fresh checkpoint before replenishing. A’s callback-funded spend tests both task identity and ordering. C’s `completed.empty()` does not establish that the other spender even rechecked before the next deposit. A’s immediate `done()` count also assumes completion by the time both pre-check callbacks have been observed.

**Set 5 — B strongest overall.** B verifies fresh progress from both waiters, explicitly checks the larger waiter again after overtaking, and exercises scarce-credit contention. A uniquely proves partial funds remain independently spendable. However, A does not require the larger waiter to recheck after `add(1)`; its subsequent checkpoint is armed for `add(4)` instead.

**Set 6 — A and C strongest.** A checks both partial-credit wakeups and exact concurrent remainders; C adds task-bound checkpoints and explicit callback ownership. A’s competition test funds both jobs immediately, so never establishes exclusion under scarcity. C’s `test_checked_runs_in_spending_task_before_each_check` observes only one immediately affordable check, not repeated checks or ordering. B cancels immediately after depositing, before confirming a recheck.

## Testing interface

Prefer task-bound, arm-before-trigger checkpoints over caller-supplied events. Add a managed `first_completed` operation that identifies the winner and lets tests verify fresh loser checkpoints without assuming scheduling order. Preserve bounded cancellation and draining; ordinary `gather()` failure does not automatically cancel sibling awaitables.

## Key (withheld until after review)

- 1A: luna-1 behavior
- 1B: luna-1 fresh
- 1C: luna-1 example
- 2A: sol-2 fresh
- 2B: sol-2 behavior
- 3A: luna-2 fresh
- 3B: luna-2 example
- 3C: luna-2 behavior
- 4A: sol-1 example
- 4B: sol-1 behavior
- 4C: sol-1 fresh
- 5A: terra-2 fresh
- 5B: terra-2 example
- 6A: terra-1 behavior
- 6B: terra-1 example
- 6C: terra-1 fresh

# updates — contract review

## Review

**Set 1 — B and C.** B provides the strongest synchronization: each reader has an independently armed, task-bound checkpoint before the unrelated publish. C uniquely demonstrates that a callback can make a previously waiting read eligible on retry, verifying callback ordering rather than just invocation. A additionally exercises four concurrent readers across topics. **Gap:** A and C’s raw events do not inherently establish callback ownership; their explicit task-identity checks cover selected scenarios only.

**Set 2 — B.** The cancellation test distinguishes two surviving readers with different eligibility thresholds, while the coalescing test verifies the latest of three publications. A’s future-cursor test correctly clears its event before each trigger. **Gap:** Neither suite demonstrates that two simultaneously eligible waiting readers both receive the same publication. Sequential non-consuming reads do not establish broadcast behavior.

**Set 3 — B.** Its cursor test requires fresh checkpoints after both unrelated and equal-revision publications, and its cancellation test verifies identical coalesced results for both survivors. **Gap:** A clears `third_checked` after awaiting `second` but never waits for it or checks `third.done()` before revision 3. The final result does not establish that the third reader rechecked at revision 2.

**Set 4 — A, B and C, for complementary strengths.** A verifies callback task identity across retries and explicitly observes a final callback. B verifies both survivors freshly recheck an unrelated publication after cancellation. C uses task-bound checkpoints and demonstrates that a newly started waiter still works after cancellation. **Gap:** C’s coalescing test checks both returned values but not whether either reader invoked its callback on the successful retry.

**Set 5 — C.** It combines same-revision broadcast, explicitly refreshed unrelated-publication checkpoints, coalescing and verified cancellation propagation. A has the strongest simultaneous unrelated-wakeup check. **Gap:** A catches `CancelledError` without failing on normal return, so swallowed cancellation can pass. B’s “every publish” test observes only the first reader’s unrelated recheck; the second could have slept through it.

**Set 6 — A and C.** A verifies a surviving reader freshly rechecks after cancellation and tests an equal cursor. C provides stronger checkpoint ownership. **Gap:** B cancels its sole waiter before publishing the eligible value; a subsequent immediate read cannot establish that cancellation preserved another pending reader.

## Cleanup and interface

`TaskGroup` provides structured ownership, but cancellation-resistant children can delay timeout exit. The shared probe bounds draining, although a cleanup timeout can leave a live task. Set 6 B’s manual cleanup also risks swallowing caller cancellation. Several direct reads in Sets 5–6 lack local deadlines.

**Recommendation:** Prefer the task-bound `still_blocked()` interface, arming every relevant reader immediately before a synchronous trigger. Add a corresponding `completes_after_check()` assertion requiring a fresh owner-verified callback before successful completion. This would cover the final eligibility check without relying on manually cleared events.

## Key (withheld until after review)

- 1A: sol-1 example
- 1B: sol-1 fresh
- 1C: sol-1 behavior
- 2A: terra-1 example
- 2B: terra-1 fresh
- 3A: terra-2 example
- 3B: terra-2 behavior
- 4A: sol-2 behavior
- 4B: sol-2 example
- 4C: sol-2 fresh
- 5A: luna-2 example
- 5B: luna-2 fresh
- 5C: luna-2 behavior
- 6A: luna-1 behavior
- 6B: luna-1 example
- 6C: luna-1 fresh

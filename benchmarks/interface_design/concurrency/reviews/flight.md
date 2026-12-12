# flight — async review

### Set 1 — D strongest, A close

D checks fresh `attempted` checkpoints for both followers, explicitly observes `CancelledError`, and verifies that the leader and replacement remain pending after another key succeeds. Distinct return values, forbidden-compute counts, and cached reads of both keys protect against cross-key contamination, duplicate computation, and loss of the shared flight. `TaskGroup` provides structured task ownership.

A also has strong checks, including independent progress with a follower waiting and a cached read before releasing the leader. Its cancellation scenario, however, does not exercise another key after cancellation.

B checks independent progress before the replacement joins, so it could miss interference specifically caused by a replacement waiting. C owns and drains its tasks, but its final `gather` has no cleanup deadline.

### Set 2 — C strongest; B and D close

C verifies pending state at fresh checkpoints, checks the leader both after cancellation and after replacement admission, and compares computation counts before release and after cached reads. Its managed cancellation verifies both an accepted cancellation request and actual task cancellation. The independent-key test rechecks both pending operations after the other task completes.

B has similarly strong behavioral coverage and structured ownership. D correctly clears `attempted` before the secondary request, making `still_blocked` meaningful rather than recycling an old signal. However, its leader has a separate two-second release deadline spanning multiple individually timed operations, creating an avoidable timing dependency.

A’s explicit cleanup is preferable to abandoning tasks, although timing out a `gather` is not a hard bound against cancellation-resistant children.

### Set 3 — C strongest behavioral coverage, with a serious ownership defect

C checks pending followers at fresh checkpoints, requires cancellation propagation, verifies replacement progress and computation counts, and demonstrates independent-key completion before releasing the first key. It also checks cached values and recomputation.

**Its raw tasks lack failure-path ownership.** `asyncio.timeout` alone does not cancel and drain every spawned child. A failed assertion before release can leave a leader or follower stranded.

D has stronger ownership and separate forbidden-compute counters, but omits independent-key progress entirely. A exercises independent progress but never counts follower computations, so an implementation that runs and discards a follower’s result could pass. B clears the event but never asserts either follower is pending; an already-cancelled first follower could satisfy its exception check.

### Recommendation

Document a canonical **clear → launch → await checkpoint → assert pending → cancel or release → verify result** sequence, explicitly distinguishing sticky-event observation from proof that an operation remains pending.

## Key (withheld until after review)

- 1A: terra managed
- 1B: terra behavior
- 1C: terra baseline
- 1D: terra example
- 2A: sol baseline
- 2B: sol example
- 2C: sol managed
- 2D: sol behavior
- 3A: luna managed
- 3B: luna baseline
- 3C: luna example
- 3D: luna behavior

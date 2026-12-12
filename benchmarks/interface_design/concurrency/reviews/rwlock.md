# rwlock — async review

## Set 1 — A and B, with complementary strengths

- **A** correctly clears the event before the first reader releases, observes the writer’s fresh retry, and verifies it remains pending. It also checks that the subsequently admitted writer actually excludes a reader, catching a writer that returns without establishing ownership.
- **B** has the stronger cancellation scenario: cancellation must propagate, and a successor writer must remain blocked behind the original reader before eventually acquiring. A and C release that reader before starting the successor, weakening protection against cancellation corrupting holder state.
- B and C clear `write_checked` **after** the first release, contrary to the checkpoint protocol. This risks discarding the retry notification if the release yields.
- **D** releases its successful reader twice: once in the normal path and again in `finally`. This corrupts the reader count. Its cancellation scenario also does not freshly establish that the existing writer remains exclusive after cancellation.

None consistently verifies fresh final admission checks.

## Set 2 — A, B and C tied on behavioral coverage

All three establish fresh initial, intermediate and final checkpoints, verify cancellation propagation, and require the successor to remain blocked until the outstanding reader releases. That last check distinguishes actual holder preservation from mere eventual progress.

- **A** explicitly verifies the final event was set after completion; B and C await it before completion. Both approaches establish a fresh retry.
- **B** has particularly good acquisition-aware cleanup, including exceptional paths, although its cleanup `gather` is unbounded.
- **C** owns tasks through a `TaskGroup`, but that does not automatically release successfully acquired locks on assertion failures.
- **D** verifies eventual completion but omits fresh final retry checks. It could miss an implementation that wakes and returns without repeating the admission check.

## Set 3 — A, C and D tied

All three combine fresh retry observations, explicit pending checks, verified cancellation, successor exclusion and progress, writer-versus-writer exclusion, and structured release ownership. Their cleanup accounts for successful acquisitions rather than merely retiring tasks.

**B** also has strong behavioral coverage and useful explicit entry markers. However, an unset `entered` event does not establish that the operation remains pending. In particular, a writer that spontaneously cancels after checking admission could satisfy its cancellation assertions without the test’s cancellation request causing anything. The managed helpers explicitly verify that cancellation was requested successfully.

## Recommendation

Document and demonstrate a canonical **clear → trigger → await fresh checkpoint → assert pending or completion** sequence, including final retries, and explicitly distinguish task cleanup from releasing successfully acquired resources.

## Key (withheld until after review)

- 1A: luna managed
- 1B: luna behavior
- 1C: luna example
- 1D: luna baseline
- 2A: terra managed
- 2B: terra baseline
- 2C: terra example
- 2D: terra behavior
- 3A: sol behavior
- 3B: sol example
- 3C: sol managed
- 3D: sol baseline

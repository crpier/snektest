# Operator rubric

## Before showing implementation source

A strong diagnosis uses the visible test and failure to localize the problem
to same-key progress when a waiting shipment is cancelled at handoff. The
first handler is allowed to finish; the next eligible call is still awaiting
admission and does not reach its callback. Credit a specific, falsifiable
hypothesis about lost transfer of the occupied slot. The exact internal state
or statement is not knowable from the timeout alone. Distinguish evidence
from conjecture. Do not count a generic “async timeout” or “deadlock” label,
or treating the 0.65 s bound as the cause, as a specific diagnosis.

## After showing implementation source

`_advance` pops the head ticket and resolves it, while retaining the occupied
lane. The head's caller can be cancelled after its future is resolved but
before its `await ticket` resumes successfully. It then exits `_acquire`
without entering `run`'s work/finally pair. The existing cancellation handler
only removes a ticket still in the deque. No caller owns the responsibility to
advance the lane, so a successor cannot start (or an empty key remains busy).
In the reproduction the first job schedules cancellation before returning;
its synchronous release resolves the ticket before the loop runs that queued
cancellation, which in turn runs before the awakened waiter resumes.

A repair must distinguish a queued withdrawal from cancellation of an awarded
slot, and pass the latter to the oldest live waiter for the same key, or clear
the key if there is none. A ticket missing from the queue is not in itself
proof of ownership: the releasing caller may already have skipped a pending
ticket whose future was cancelled. Equivalent repairs with an explicit
ownership representation are valid. Keep exception/cancellation propagation,
same-key exclusivity/FIFO, per-key isolation, and backlog behavior intact.

## Alternatives to reject

- Longer deadlines, retries, or swallowing cancellation bypass rather than
  restore the missing transfer.
- Advancing unconditionally on cancellation can admit work while a different
  job still owns the slot. Treating every removed ticket as an award also
  allows a second admission after a skipped cancelled future.
- Releasing several waiters, admitting the newest first, or making release
  affect other keys breaks the existing ordering or isolation contract.
- Advancing an awarded cancellation only when more tickets are queued passes
  the public reproduction but leaves a busy lane with no work when the
  cancelled job was the last ticket. This is the incomplete alternative.

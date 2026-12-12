## Exploratory challenges after review

These are separate from the three primary mutations per subject. Reviewers
noticed that a scenario could pass a simple handoff without testing what the
handoff changed. Before examining primary fault counts, add one follow-up
fault per subject. Do not combine these with the primary ranking.

- Mailbox: a cancelled producer replaces the head instead of making space.
- Limiter: cancellation mints an extra credit only after the next admission.
- RWLock: while a writer holds the lock, a second writer may barge in.
- Cache: follower executes its compute callback unnecessarily after the leader
  finishes, discards the duplicate computation and returns the correct answer.

Use the same isolated assertion rule. Treat unexercised paths separately.
Only the RWLock writer/writer case goes beyond the specifically requested
schedules; writers are described as exclusive. One fault per scenario cannot
stand in for arbitrary concurrent executions.

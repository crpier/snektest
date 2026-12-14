# Operator rubric: delivery outbox startup

## First useful evidence

- The failing occurrence is an **ERROR before the test body can poll**:
  `prepared_outbox (function) -> connected_outbox (function)`. The visible
  "could not open delivery queue" is the service boundary, not a diagnosis.
  The cause shows the relay processed a replay seal at 0 when startup required
  3. That localizes the problem to replay/readiness, not live submission,
  fixture scope, an assertion, or a deadline.
- At that point a missing/truncated journal (or the wrong journal chosen by
  setup), a read-window error that selects no rows, and sealing before rows
  become visible are credible possibilities. A seal mismatch alone doesn't
  tell them apart. A focused view of `connected_outbox` only shows a borrowed
  root and a context manager; inspect the seed passed into `prepared_outbox`
  or read the generated spool to learn what's actually there.
- The useful discriminating observation is that the actual seed
  (`_overnight_batch`) writes watermarks `delivered=0`, `committed=3` and
  valid consecutive rows 1–3. Follow those values to the window and then to
  the rows handed to the relay: the service requests `(3, 3]` and hands it
  an empty tuple. An in-order seal confirming 0 is then expected. Equivalent
  evidence from a bounded inspection or a scratch reproduction is fine;
  merely naming the files/functions in the traceback is not.

## Diagnosis and acceptable repair

In the service's spool loader, `ReplayWindow.after` gets the committed
watermark rather than the delivered watermark. It excludes all pending
records; the committed watermark belongs only at `through`. The reader uses
an exclusive lower bound. Keep the seal and await it: the repair must make
exactly `(delivered, committed]` ready, in order, and fail closed for an
incomplete committed range. The fixed control corrects the bound without
modifying the reader or the relay.

## Incomplete alternatives

- The shallow control uses zero as the resume cursor. That works with the
  public batch (nothing has been delivered), but it exposes acknowledged
  rows retained in a real spool. The first hidden check opens such a spool
  successfully and fails on the first returned delivery, not on an error
  type or a private implementation detail. Restarting at the first retained
  row instead of honoring the checkpoint has the same problem.
- Retained history also has a staged tail; allowing it into the queue,
  moving live work ahead of recovered work, or renumbering live submissions
  from the journal's last physical row fails the observable delivery checks.
- Reading from zero through a compacted journal, or assuming sequence
  numbers restart at 1 on each launch, is not valid. The compacted case starts
  after a nonzero checkpoint without the delivered prefix.
- Treating EOF as successful readiness, swallowing the startup error, or
  accepting just whatever prefix is present can expose partial work. The
  hidden check tests both a missing tail and an interior gap, then restores
  the files and verifies successful replay. Extending the timeout or
  retrying the same input doesn't fix the selected window.

The hidden entry point imports only the normal service and delivery value,
uses new temporary spools, and prints `VERIFIED` only after all checks pass.

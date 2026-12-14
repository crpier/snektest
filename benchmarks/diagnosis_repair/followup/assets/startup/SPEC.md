# Local delivery outbox

`async with open_outbox(root) as outbox` opens a local delivery queue on the
current asyncio loop. The service reads, but never changes, the spool files
under `root`:

- `state.json` contains nonnegative integer watermarks `delivered` and
  `committed`, with `delivered <= committed`. Zero means no delivery yet.
- `journal.jsonl` contains one JSON object per line, with a positive integer
  `sequence` and string `recipient` and `body`. Records are in increasing
  sequence order. The journal may retain already delivered records or have
  dropped them. Records after `committed` are staged, not ready for delivery.

At context entry, every record numbered `delivered + 1` through `committed`
must be ready, in sequence order, with no older or staged records in the ready
queue. If the required files cannot be read, the checkpoint or replay data is
invalid, or the committed range is incomplete, entering raises `StartupError`
without yielding a queue.

`outbox.take_ready()` removes and returns the oldest ready `Delivery` or
returns `None` if there is none. While the context is open,
`await outbox.submit(recipient, body)` adds a new in-memory delivery at the
back, assigns the next sequence (starting at `committed + 1`), and returns
that delivery once it's ready. These live submissions are not persisted.

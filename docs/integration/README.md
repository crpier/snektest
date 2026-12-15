# Integration testing cookbook

Use the smallest real boundary that can prove the behavior. The two base recipes
use loopback TCP, SQLite, files, and an asyncio queue. An optional Linux recipe
adds real OS notification delivery. The application code is included so you can
run each recipe before adapting it to your project.

## Run the examples

From the repository root in a POSIX shell with `uv`, copy the examples to a
scratch project. The `.py.txt` sources are inert until copied. The typing extra
installs ty; the applications themselves use the standard library.

```sh
recipes="$PWD/docs/integration"
scratch=$(mktemp -d)
cp "$recipes/test_reservations.py.txt" "$scratch/test_reservations.py"
mkdir "$scratch/inbox"
: > "$scratch/inbox/__init__.py"
cp "$recipes/preview_inbox.py.txt" "$scratch/inbox/preview_inbox.py"
cp "$recipes/test_preview_inbox.py.txt" "$scratch/inbox/test_preview_inbox.py"
cd "$scratch"
uv init --bare --no-workspace --vcs none --python 3.15
uv add 'snektest[typing]==0.17.0'

cat > ty.toml <<'EOF'
[rules]
all = "error"

[analysis]
strict-equality-semantics = true
strict-generic-narrowing = true
EOF
uv run --locked ty check
uv run --locked snektest --no-cache --collect-only
uv run --locked snektest --no-cache --backend asyncio --timeout 10
uv run --locked snektest --no-cache --backend asyncio --timeout 10 --workers 2
```

Keep the scratch project for the failure drills below; delete it when finished.
In CI, also give the command an outer deadline. An async timeout cannot stop a
synchronous handler, filesystem call, or stuck shutdown. Mark network I/O `slow`
even on loopback; the SQLite-only test, file tests, and local watcher use
`medium` for local I/O or threads. Bind the results of actions (such as a `POST`
or a scan) before asserting on them.

## Loopback HTTP and SQLite: reserve stock, reject safely, retry

In [test_reservations.py.txt](test_reservations.py.txt), each test copies a
closed, committed SQLite template. The session fixture caches the template per
execution process, not a writable connection shared by tests. A plain file copy
is appropriate for this quiescent database with no WAL sidecar; for a live or
WAL-mode template use SQLite's `backup()` API instead. Keep mutable rows in the
copy if the application commits or uses multiple connections.

- **Ready means a client can use the service.** Bind to `127.0.0.1:0` so the OS
  chooses the port. The listener is bound before the fixture yields the port;
  the first bounded `GET /stock` proves that a handler can read the initialized
  database. Use the actual client, not a sleep or a thread-alive check. Close
  each connection and response. The fixture shuts down and joins the server
  before Snektest removes the database directory. This is a local HTTP example,
  not a production server or a load test.
- **A rejection is a contract, not just an error status.** An oversized
  reservation returns `409` and `insufficient-stock`. Check both, see unchanged
  stock through a fresh request, then reserve all three units and read zero
  back. This rules out a server that merely reports an error or always rejects.
  A handler crash returns `500` here. Scoped `capture_logs` also checks that the
  rejected request did not log an unexpected exception. That capture sees the
  handler thread in the same process, not a separate service's logs.
- **Check rollback before closing the writer.** Let the SQLite transaction
  context see the rejection before `assert_raises` catches it. Query the same
  connection while it's still open; closing it could otherwise hide a missing
  rollback. `with db:` manages the transaction, not the connection. For a test
  that needs only disposable writes on one connection, a fixture can roll them
  back in `finally`; that is isolation, not a test of commit visibility. Print
  `uv run --locked snektest --example transactions` for that fixture pattern.
- **Interrupt the transport at a known point.** Send one of two declared bytes
  and half-close the TCP connection. The real server receives EOF, rejects the
  incomplete request, and leaves stock unchanged. Send a complete request on a
  new connection and verify the applied effect. This is a retry *before* any
  write; if your client can lose a reply *after* commit, test a retry with the
  same idempotency key and read back exactly one effect. Don't assume every
  disconnect means the operation was rolled back.

## File arrivals and queued previews: separate submission from effects

In [test_preview_inbox.py.txt](test_preview_inbox.py.txt), a producer writes a
`.part` file and renames it to its immutable `.txt` name on the same filesystem.
Pass the **destination** to the `file_arrived()` entry point in
[PreviewInbox](preview_inbox.py.txt). In the recovery case, perform the move but
omit notification and invoke the periodic job's `scan_once()` entry point. This
tests the real filesystem and application entry points, not OS notification
delivery or the scheduler's cadence.

1. Check what got submitted **before** waiting on it. A `.part` file isn't
   eligible; the accepted move or scan reports what got queued, not what ran.
2. Await the next review notification without filtering for the desired ID.
   Check its actual filename and content. At this point the worker has dequeued
   and read the file, but cannot publish until its approval event is set.
3. While the first worker waits, scan again and let another worker publish a
   different file. Assert the scan submitted only the new file, then observe its
   preview while the first is still unpublished. The handshake exercises an
   actual overlap, not just two calls in sequence.
4. Release the first job and await its completion. Read the resulting file;
   a completion receipt alone doesn't prove the contents are right. The task
   group cancels and joins outstanding workers on failure. Don't leave a task
   waiting for approval when you exit a task group *normally*.

The queue is process-local, not a durable broker. The scan can recover from a
missed move notification because the source file persists. Deduplication here
assumes unique immutable filenames and one event loop, not coordination between
service processes. `--workers 2` gives tests separate processes and disposable
resources; it does not turn the application's asyncio queue into a shared queue.

## Optional on Linux: deliver a real move through inotify

In the same scratch shell, opt in by installing [`watchdog`](https://pypi.org/project/watchdog/6.0.0/)
**only in the scratch project** and copying the extra test. Leave this step out
on other platforms or to run just the two base recipes without `watchdog`.

```sh
uv add 'watchdog==6.0.0'
cp "$recipes/test_preview_watcher.py.txt" inbox/test_preview_watcher.py
uv run --locked ty check
selector=inbox/test_preview_watcher.py::test_os_move_publishes_preview
uv run --locked snektest --no-cache --collect-only "$selector"
uv run --locked snektest --no-cache --backend asyncio --timeout 10 "$selector"
uv run --locked snektest --no-cache --backend asyncio --timeout 10 --workers 2 "$selector"
```

[The adapter](test_preview_watcher.py.txt) imports the same `PreviewInbox` as the
portable file test. It selects `InotifyObserver` explicitly, not a polling
fallback. With the pinned version, `start()` installs the inotify watch before
returning, so the fixture yields a ready watch **before** the producer runs. No
sleep or thread-alive check is needed. The watchdog thread hands the path to the
asyncio loop with `call_soon_threadsafe`; the loop owns the queue and calls
`file_arrived()`. The test takes the next file move regardless of filename.
It checks the actual destination and acceptance before waiting for a review,
then approves the review and reads back the published preview. There is no
recovery scan that could make the test pass if the notification was missed.

The fixture stops and joins the observer on failure as well as on success,
before managed directory removal. Event and worker waits are bounded. Watchdog
can block internally during shutdown, so keep the outer deadline. This covers
one paired rename in a private directory on a local Linux filesystem that
supports inotify. It does not cover moves from outside the watched directory,
queue overflow, network mounts, or other platforms' watcher backends.

## Prove the tests fail for the right reason

Make one change at a time in the scratch copies. Collect the indicated exact
selector, then run it (for example, in the same scratch shell):

```sh
selector=test_reservations.py::test_short_upload_can_retry
uv run --locked snektest --no-cache --collect-only "$selector"
uv run --locked snektest --no-cache --backend asyncio --timeout 10 "$selector"
```

| Introduce this defect | Exact selector | Expect a failing assertion about |
| --- | --- | --- |
| In `reserve`, raise `RuntimeError("reservation crashed")` instead of `InsufficientStock`. | `test_reservations.py::test_rejection_preserves_stock_for_retry` | `500 internal-error` instead of the promised `409 insufficient-stock`. |
| In `reserve`, commit just before raising `InsufficientStock`. | `test_reservations.py::test_rejected_transaction_rolls_back_before_close` | Stock is `-1`, not `3`, after rejection. |
| Remove the `len(body) != length` guard and its return. | `test_reservations.py::test_short_upload_can_retry` | The partial upload gets `201`, not `400`. |
| Remove `or path in self._active` from `file_arrived` in `inbox/preview_inbox.py`. | `inbox/test_preview_inbox.py::test_scan_recovers_missed_move_without_duplicate_work` | The overlapping scan submits both files, not just `fresh.txt`. |
| In `work_once`, write the full source text to the staging file instead of the preview. | `inbox/test_preview_inbox.py::test_move_enqueues_but_does_not_publish` | The receipt is right, but the published file contains the detail line. |
| In the optional Linux adapter, forward `event.src_path` instead of `event.dest_path`. | `inbox/test_preview_watcher.py::test_os_move_publishes_preview` | The delivered path ends in `memo.part`, not `memo.txt`. |

A timeout or collection error isn't a successful drill. Restore the original
copies and rerun. Use the console's `Rerun:` command to select the failing test
in the same environment.

## Explore more orders without sharing attempt state

Start with a fixed, named test for the overlap you need to prove. When there
are several legal orders, see [controlled stateful testing](../controlled-stateful-testing.md)
and print `uv run --locked snektest --example stateful`. It includes a generated
property and `test_stale_delivery`, its fixed-order counterpart. Construct
mutable directories, databases, and queues inside each property attempt (for
example with `tempfile.TemporaryDirectory`) and stop any tasks before leaving
that context. A Snektest function fixture lives through the entire property,
not one generate/shrink/replay attempt. Assert after each meaningful step so
later recovery can't hide a bad intermediate result. A rerun selector selects
the entire property, not one draw sequence; promote a useful shrunk sequence
to an ordinary regression you can select directly.

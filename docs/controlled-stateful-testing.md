# Cookbook: test the order in which work happens

A document has been deleted. Can a delayed preview job make it visible again?
If you always finish processing before deleting, even the broken application
might pass. Make the order a **test input** instead of hoping to hit a race.

This recipe uses `@test_hypothesis(st.data())`, ordinary Python, and an
application operation you can control. It does not install a scheduler. You can
run just these tests with Snektest alongside an existing suite; give each runner
its own discovery path.

## Pick the least machinery that can expose the bug

| What would go wrong? | What to control | What to observe |
| --- | --- | --- |
| A delayed job publishes after deletion. | Keep its input pending. Choose whether to delete before or after processing. | Can a client retrieve the preview? |
| A slow response overwrites a newer one. | Hold each response until the test releases it. | Which version does the replica serve after each delivery? |
| Two workers both believe they acquired one job. | Pause both after their reads, before either writes. | Which callers reported success, and who owns the committed row? |

Start with a fixed `@test` if you know the one ordering that matters. Use a
property to explore more orders when a choice changes what's possible next.
For pure delivery rules, a list of pending values may be enough. Use real
tasks when the operation must already be in progress.

## Start just before the order matters

Suppose a worker has rendered a preview to disk and queued a second job to
publish it. The document is still pending. Don't make Hypothesis rediscover
that state by chance. Reach it the same way in every example, then vary what
happens next:

- **Cleanup, then publish:** the staged file still belongs to the current
  revision. The preview should become readable. A cleanup job that keeps only
  *published* files can strand the revision in the pending state.
- **Replace, then publish the old job:** the old file no longer belongs to the
  current revision. A stale job must not mark the replacement ready. Check
  that the preview remains unavailable until the new job actually publishes it.

The bundled `test_publication_order` uses `st.permutations()` because all three
operations can be attempted once in any order. It checks visibility after each
step and finishes the replacement, so a system that never publishes can't pass.
A generated permutation includes the whole input, even actions after a failing
check. It need not be the shortest failing prefix. If every order is a hard
requirement, enumerate the small set explicitly with `itertools.permutations`
and `@cases`. When one step enables another, draw from a changing menu instead.

## Try both patterns

In a project with Snektest installed, use a scratch directory for the printed
example. These shell commands use the default asyncio backend explicitly:

```bash
scratch=$(mktemp -d)
uv run snektest --example stateful > "$scratch/test_stateful.py"
uv run snektest --no-cache --backend asyncio --collect-only "$scratch/test_stateful.py"
uv run snektest --no-cache --backend asyncio "$scratch/test_stateful.py::test_publication_order"
uv run snektest --no-cache --backend asyncio "$scratch/test_stateful.py::test_replica_converges"
uv run snektest --no-cache --backend asyncio "$scratch/test_stateful.py::test_stale_delivery"
```

In the [example source](../snektest/examples/stateful.py), try changing
`_Document.cleanup` in the scratch copy to remove every unpublished render.
Look for the order that made the preview disappear. Restore the original
before trying the async property.

### An update arrives late

The replica accepts
an async transport callable. The test supplies a transport for each version.
The replica still decides whether to apply the response. The property checks
that the replica serves the highest version **delivered so far**, not the highest
version submitted. This distinction matters while responses are in flight.

Try a defect in the scratch copy: make `_Replica.receive` assign the incoming
version unconditionally. Rerun both selectors. An order that exposes the bug
is version 2 followed by version 1. The property labels the version count and
each delivery; the ordinary test pins that exact order. Restore the guard and
check that both pass. A timeout instead of a stale-version assertion is not a
successful reproduction.

### Readiness, release and completion are different facts

1. **Ready:** the operation reaches the chosen point and signals `ready` before
   waiting on its own `release` event. Task creation or an unfinished task does
   not prove it got there. If a valid path can finish without reaching that
   point, handle that outcome explicitly rather than waiting forever.
2. **Released:** draw from the current pending IDs, remove the chosen entry,
   then signal its event. That gives permission to continue; it doesn't tell
   you what happened. Use a stable ID per occurrence, not a shared task name
   or whichever task happened to start first. For retries, distinguish the
   business ID from the attempt number.
3. **Complete:** await the selected task before inspecting the replica. If a
   task only publishes another job, its completion means publication, not that
   the child ran. Check a receipt, a committed row from a separate connection,
   or a public response appropriate to the requirement.

**Wait for completion, not the expected answer.** For example, wait for the
worker to report the retry it scheduled for this task ID, then assert the
delay. Waiting for the exact text “Retry in 2s” hides a real “Retry in 180s”
behind a timeout. Prefer a structured receipt if available; worker log text
can change on upgrade. To test that a job was *not* published, first establish
that its producer finished and no independent consumer could have taken it.

The example drains every entry on success. A failing assertion leaves the
`TaskGroup` exceptionally, so it cancels and joins outstanding deliveries.
On a **normal** early exit an asyncio task group waits for its children; cancel
and join work you intend to abandon. Bound the test, but don't use a timeout or
sleep as evidence of readiness. A CLI async timeout covers the whole property.

## Adapt it: Flask, a watcher, Celery and a periodic recovery script

Consider a Flask upload that creates a document and a file. A watcher callback
and a periodic scan can both enqueue a build. The build reads the file and
publishes a child job carrying the preview text. Deletion removes the document,
file and any existing preview. The rule here is specific: **after a successful
delete, clients must not retrieve that document's preview**, even if a child
already holds the text. Use a fresh document ID; if IDs can be reused, test the
document generation separately.

### 1. Establish that the test can see the effect

Use the Flask test client to upload a known file. Trigger a build, let the
child store its result, and check the preview's contents. Delete the document
and check that the preview endpoint now returns the expected not-found
response. This positive path rules out an endpoint that always returns 404.
Also check that the build really left a pending child **before** allowing the
child to run. With Celery eager execution, that gap can disappear and a broken
application can pass the ordering test.

### 2. Offer only actions that can happen now

For each example, upload once. Then construct a small, consistently ordered
menu from application state and actual pending work:

| Action | When to offer it | Run one step |
| --- | --- | --- |
| Watcher | File exists and this notification hasn't been delivered. | Call the same callback that handles a published file. |
| Recovery | The document is live and the scan hasn't run yet. | Invoke the script's run-once function on the isolated directory. |
| Build | A build is ready. | Execute the next build and let it publish its child. |
| Delete | The document is live. | Send the real DELETE request and check its result. |
| Store | A preview job is ready, **even after deletion**. | Execute that job with the data it originally received. |

Use a bounded loop. Draw one action with `data.draw(st.sampled_from(actions),
label=...)` in the property, perform it, then rebuild the menu. Stop when the
menu is empty. With one watcher event, one scan, one deletion and at most one
child per build, seven steps suffice here. If retries are possible, set a
separate bound and decide what must still hold with pending work. A bounded
prefix cannot prove eventual completion.

Check the preview endpoint after **every** step following deletion. Don't
remove pending jobs from the menu just because the document vanished: doing
that would encode the desired behavior in the test driver. One short failing
sequence is **watcher → build → delete → store**. A later cleanup scan might
hide the failure if you checked only at the end.

### 3. Decide what to run for real

- **Fast exploration:** if your application already accepts a dispatch callable,
  retain pending arguments and call the real handler when selected. Keep the
  payload as it was at publication, not a reference to mutable current state.
- **Check actual publication:** with dedicated queues and no competing workers,
  a test can choose a ready queue and consume its head. In a disposable Celery
  setup, `.delay()` and `.apply_async()` published real messages through Kombu's
  memory transport. Calling the registered task's `apply` locally exercised
  handler logic, not worker acknowledgment, routing, retries or redelivery.
  A FIFO queue doesn't let you choose an arbitrary message in the middle.
- **Confirm a discovered sequence:** where routing permits, start an isolated
  worker for builds only. Wait for the build result and verify the child is
  pending. Delete through Flask, then let a worker consume the child queue and
  wait for its result. Check the HTTP response. This is a focused integration
  test, not a reason to start workers for every shrink attempt. An embedded
  worker with an in-memory transport is not a production broker or process pool.

Calling the callback and running the scan once test their application behavior,
not OS notification delivery or the actual cron schedule. Test those separately
if they're the suspected source of failure. See the [Flask test client](https://flask.palletsprojects.com/en/stable/testing/)
and [Celery testing guidance](https://docs.celeryq.dev/en/stable/userguide/testing.html).

## When reordering whole jobs isn't enough

Suppose a claimant reads an unowned database row, awaits eligibility, then
writes the owner. Running Ada's entire claim before Bea's, or vice versa, can
pass even when the update is unconditional. Instead, hold each real eligibility
result before returning it to the caller. Wait until both calls have completed
their reads. Release one, await the claim, read committed ownership, then do
the same for the other. Check **exactly one** successful claim and that the
owner is the successful claimant. Checking just the final row can miss two
successes. This tests a specific read/write gap, not arbitrary SQL scheduling.

## Keep failures reproducible

- Create mutable state inside the property body for **each** generation, shrink
  and replay attempt. Share expensive infrastructure only if you can isolate its
  contents. A fresh function-fixture call starts setup again; it doesn't run
  teardown before the next example. Enter a context manager inside the property
  for per-attempt cleanup. For example, two SQLite writers may be fresh yet
  contend for the same lock. Enter the transaction in the body and roll it
  back on every exit, including a discarded example. For a test of committed
  data, give each attempt its own database instead. Async cleanup belongs in
  the owning task, not a synchronous Hypothesis callback on a worker thread.
  Stop producers before disposing of their resources.
- Use disposable directories, databases and broker namespaces. Verify that
  the next attempt starts empty even after an exception. In-memory transports
  can share process state. In the Celery example, deleting queues alone left
  work behind; explicitly purging the test-owned queues before deletion removed
  it. Never purge shared queues or run generated operations on live data.
- Draw small IDs rather than whole payloads. In the example task or directly
  awaited helpers, use `hypothesis.note()` to explain the last few **effects**:
  for example, “push #1 completed; visible version fell from 2 to 1”. A single
  long note can lose its tail. Keep a short summary separate from any history;
  indicate omitted steps. Diagnostics are not redacted.
- `Rerun:` selects a property, not one draw sequence. Hypothesis can shrink the
  choices the test made, not external scheduling. For temporary reproduction
  use `print_blob=True` with matching Hypothesis and test code. Keep the
  meaningful steps as an ordinary named regression for the long term. Snektest
  `--shuffle` changes the order of **tests**, not operations within one test.
- When reading JSON, inspect notes on both the group and its nested exceptions.
  Check `captured_output` too: Hypothesis can print the example there on blob
  replay instead of attaching notes. Captured prints can span many attempts;
  don't combine them into one trace. Run through the same project launcher if
  it supplies the disposable environment.

See the [Flask/Celery experiment](../benchmarks/controlled-delivery.md) for
which checks found defects before and after the failing orders were known.

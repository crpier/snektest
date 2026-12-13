# What controlled delivery found in a Flask/Celery application

[Run the two publication regressions](controlled_delivery/README.md) · [Testing cookbook](../docs/controlled-stateful-testing.md)

**Question:** Could we add useful order-sensitive tests to an existing application
without replacing its task system or writing a scheduler? For this application,
yes. The most useful test started *after* a render had finished but *before* a
second job had published the preview. Neither a broad generator nor a running
worker reliably put a cleanup job into that gap.

## What was held constant

We built a small application in the style of an existing project, not a
customer's repository. We froze 382 lines of app code, the requirements and
10 passing pytest cases before preparing the new checks and seven independent
single-defect copies. The checks and faults were prepared separately against
the frozen application. No changes were needed to introduce the new tests
into the reference application or to its existing tests. The project already
accepted a private data directory and Redis socket through its environment.
That's a substantial advantage over a system with hardcoded connections.

The Linux lab used CPython 3.15, Flask 3.1.3, Celery 5.6.3, Kombu 5.7.0,
Redis server 7.4.12, SQLite, watchdog 6.0.0, Hypothesis 6.170.27 and the
Snektest development checkout after `3bace69`. A build on one queue enqueued
a render; the render scheduled publication on its **own** queue. A watcher
and a recovery script could enqueue additional builds. Cleanup removed
obsolete files. The app used real atomic renames and SQLite transactions.

## First pass, before inspecting the faults

| Defect | Existing eager tests | Two controlled scenarios | Broad property | Live processes |
| --- | :---: | :---: | :---: | :---: |
| Old job marks replacement ready | – | Fail | – | – |
| Cleanup deletes a staged current file | – | – | – | – |
| Watcher uses old name after rename | – | Fail | – | Error |
| Recovery omits uploads | – | Fail | – | Error |
| Retry delayed 180 rather than 2 seconds | – | – | – | Error |
| Wrong whitespace normalization | Fail | Fail | Fail | Fail |
| Exact 64 KiB upload rejected | – | – | – | – |

“Fail” means a reproduced assertion about an expectation, including missing
queued work. “Error” means a timeout waiting for the desired observation or
an attempt to index a missing message, not an assertion. A dash means green
despite the defect. Across the suites, four defects failed by assertion. These
are **different tests of different behaviors**, not a comparison of framework
quality. All passed on the reference.

- The controlled checks used Flask's test client and consumed actual Redis
  queue heads. Task bodies ran locally with `apply`; their child publications
  went through Redis. We selected queues, not arbitrary messages within a FIFO.
  The property drew 3–10 legal operations, checked intermediate effects, then
  drained the queues. With a 28-example budget it found the text defect, not
  the order-sensitive ones. The fixed stale-publication scenario did better.
- Four live checks used Unix HTTP, separate Celery solo worker processes,
  scheduled retry, Linux filesystem events and independently invoked recovery
  and cleanup scripts. For watcher and recovery, we removed the sole original
  API message from a private broker with consumers stopped. For retry, neither
  watcher nor recovery ran. That prevented one route masking another. This is
  not a broker outage, a prefork pool, or a test of the cron daemon.

## Follow-ups informed by the misses

1. Start with a pending publication. A focused `st.data()` property reduced
   `cleanup → cleanup → publish` to `cleanup → publish` and reproduced via a
   native failure blob. A separate `st.permutations()` version reproduced both
   timing defects in two fresh rounds. Its fixed-length input can include
   actions not yet executed at failure. The [runnable subset](controlled_delivery/README.md)
   preserves that property, required source modules and both patches; it does
   not reproduce the larger exploratory matrix.
2. Confirm publication through a real worker. Apply build and render locally,
   then replace the document or run cleanup. Start only the publication queue's
   worker and wait for receipt and success of the specific task UUID. The stale
   job produced HTTP 500 instead of 409; cleanup left the preview at 409 instead
   of 200. Both reproduced twice. Reference and unrelated-fault controls passed.
   Celery reported success in both broken cases.
3. Wait for the retry decision, then assert the recorded delay. Check that the
   recovery command actually published a job before indexing the message. For
   the missing rename, the same observer processed a later control file while
   consumers were stopped; the earlier dispatch was missing. Add an exact-size
   upload. The follow-ups supplied assertion witnesses for all seven **known**
   defects, not seven independent discoveries.

The original compact property took 99 Python lines plus 51 lines to launch an
isolated environment, about 1.8 s for one healthy command. The five typed live
checks took 227 lines plus 312 Python support and 38 launcher lines, about 28 s
for one healthy command. These are local observations, not budgets; the portable
reproducer has additional provisioning checks. Real process management, broker
inspection, event ordering and cleanup made the live checks materially more
expensive to maintain. Keep them focused on behavior that requires those seams.

---
name: pytest
description: Write, maintain, review, or debug Python tests in projects using pytest.
---

# pytest

1. **Start from the contract.** Read the specification and public interface.
   Identify the action and what a caller can observe. For call shapes, consult
   the relevant paragraph of the [local pytest guide](../../../GUIDE.md):
   named rows, fixture injection and async configuration, or exception capture.
2. **Make the proof visible.** Keep explicit, specification-derived expected
   values in the test or its case row. Use fixtures for setup and typed helpers
   to return observations; keep the verdict in the test body. Check results and
   externally visible effects. If rejection promises unchanged state or
   recovery, observe the state and exercise the next valid operation.
3. **Own the lifetime.** Use independent cases and fresh mutable state. Give
   cleanup to the resource owner. For fixture scope or concurrent work, use the
   relevant notes below.
4. **Preserve the signal.** Run the job's `./check` on the first complete suite.
   Distinguish typing, collection, setup, body, and teardown failures before
   editing. Compare the observed result to the contract before changing an
   assertion. If revising, run the one permitted recheck.

## Pitfalls by test shape

- **Named rows:** Give `pytest.param` stable, distinct IDs. Match decorator
  names to typed function parameters. pytest passes values as-is, so register
  immutable input data and build mutable objects per case.
- **Rejection:** Wrap only the failing operation in `pytest.raises`. It also
  accepts subclasses; compare `type(caught.value)` for a promised exact type.
  `match=` searches a regex; compare `str(caught.value)` for promised exact text.
  Assert effects and recovery after the context exits.
- **Fixtures:** Request a fixture by name in a typed parameter. Requests in one
  test share the cached value; a broader-scoped fixture cannot request a
  narrower-scoped one. Keep mutable state function-scoped; share an expensive
  service or factory only if each case can isolate its data. A failed setup
  never reaches cleanup after `yield`; protect each acquisition immediately
  with a context manager or `try/finally`, before further fallible setup.
- **Async:** This job uses pytest-asyncio auto mode; use async tests and
  `@pytest.fixture` for async fixtures. A session loop does not make
  function-scoped fixtures session-scoped, or make tests concurrent. Keep
  loop-bound resources on their owning loop. Within a test, coordinate on
  readiness or completion signals with bounded waits rather than sleeps.
  Retain tasks and await them, or cancel and await them in `finally`, before
  closing the resources they use.

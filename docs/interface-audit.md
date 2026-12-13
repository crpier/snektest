# Interface audit after the declaration redesign

What does someone writing or diagnosing a test have to know? This review used
`3bace69` as the baseline, checked runtime exports against the stub, exercised
real consumers, and treated a change to when errors happen as a compatibility
change. It did not measure how frequently users make these mistakes.

## Choose by the unit of work

| Declaration | What runs | What a selector replays |
| --- | --- | --- |
| `@test` | The body once | One scenario |
| `@cases` | The body with the registered arguments | One named row |
| `@test_hypothesis` | The body for explicit and generated examples, including shrinking | The property, not one draw |
| `@test_typing` | The checker, not the body | One static contract |
| `@test_schema`, `@test_graphql` | Generated requests and checks, not the declaration body | One operation or field |
| `@test_schema_workflow` | A generated state machine, not the declaration body | The workflow, not an individual step |

Keep these distinctions. A decorator that selects an engine is not an ordinary
test plus a label. In particular, a contract assertion in an unexecuted schema
body checks nothing. Use an ordinary test or a supported native check.

## Decisions

- **Reject an inactive expectation.** An OpenAPI consumer returning documented
  HTTP 200 passed with `expected_statuses={422}` alone, locally and with one
  worker. The positive generator ignored the option. Reject that declaration
  before loading the engine or schema; don't silently change what requests are
  sent. An omitted or `None` restriction still works for positive generation.
- **Give one CLI invocation ownership of its options.** Configured JSON used
  to turn into console text if an existing progress file prevented startup.
  A raw search for `--json-output` also disagreed with the parsed last flag on
  usage errors. Parse actual option positions once, observe progress before the
  normal configuration read, then apply project defaults. Preserve explicit
  inverse overrides and the original sidecar error if config is unreadable.
  Keep `collect` and `run` independent of project configuration and history.
- **Keep session fixture validation lazy.** A type checker can prove that a
  callable accepts zero arguments without proving it declares zero parameters.
  A defaulted argument illustrates the difference. Loading an invalid session
  fixture fails, but changing it to reject the whole module at import would
  also block unrelated tests. Run fixtures still have stronger declaration
  constraints. No new scope, signature syntax or checker plugin.
- **Don't infer intent from a blank exception.** Native assertions in a
  support module and application invariants both produced `AssertionError`
  with an empty message on local and worker runs. An explicit raise can do the
  same. The source location is useful; guessing which assertions to convert to
  `FAIL` or `XFAIL` is not. Keep expectations in the test or use an explicit
  assertion helper. A caught handler exception is different again: a response
  check or scoped log observation must distinguish it from an intended error.
- **Keep the small defaults.** Use one local event loop unless process
  isolation or parallelism pays for child startup. Recollect selectors rather
  than retaining executable plans. Keep history and report writes out of
  embedding. A `Rerun:` command assumes the same environment; reuse the
  project's launcher when it creates disposable resources. `Replay order:`
  reproduces case order, not scheduling inside a case.

## #129: isolate attempts, not just objects

A real SQLite consumer on asyncio and Trio acquired a writer with
`BEGIN IMMEDIATE`, started a child and waited until it parked. The next
explicit example called the same function fixture afresh and saw the first
child still active and `database is locked`. The next **selector** succeeded:
teardown worked, but it was too late for the next **example**.

Putting the same owner in `async with` inside the property released the lock
and joined the child across explicit examples, rejected inputs, shrinking and
a cooperative deadline. With independent in-memory databases and 200 attempts,
peak simultaneous children and writer transactions fell from 200 to one. In
five alternating local runs on each backend the direct context was also faster;
these are resource counts, not a byte-memory or throughput guarantee. A sync
Hypothesis cleanup callback registered from the async body ran on the generator
thread and could not close the SQLite connection on its owner thread.

Don't slice the fixture stack at example boundaries. Setup can still be in
flight, dependencies and finalizers own tasks, and attribution of cleanup
failures would change. Schema providers also run once per selected operation
or workflow, not per request. Reconsider only if multiple real consumers cannot
express safe per-attempt ownership with a context manager and a shared factory.

## #130: preserve evidence of effects

A two-delivery consumer used stable occurrence IDs, reversed readiness, and
separate release and completion signals. Generated draws showed which action
was chosen. A short author-supplied note established the actual fault: an
older completion changed the visible version from 2 to 1. Console, JSON and
embedded results preserved this evidence for ordinary and grouped failures,
locally and in a worker on both asyncio and Trio.

With Hypothesis 6.170.27, four native blob replays put the example in captured
output rather than root exception notes. Separate failures in a group can carry
notes on different members. Don't scrape text into a new trace format. One
oversized note lost its last effect at the 100,000-character string cap; a
separate short tail retained it. Conversely, 3,000 small labelled draws survived
and produced about 210 kB of JSON. An aggregate budget would need to preserve
reproduction instructions and the decisive observation, not just clip harder.

Use the [cookbook](controlled-stateful-testing.md) and [controlled-delivery
experiment](../benchmarks/controlled-delivery.md) to reproduce the underlying
ordering pattern. No new scheduler or automatic replay is implied.

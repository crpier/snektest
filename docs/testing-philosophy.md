# Snektest testing philosophy

Write tests that state **what must be true after an action**, at the smallest
boundary that can prove it. A useful test fails for a plausible regression and
points to the broken requirement. Snektest is opinionated about making that
test easy to write, type-check, rerun, and diagnose; it does not grade test style.

## Specify behavior before choosing a tool

- Name the actor or operation, relevant starting state, and promised outcome.
  Check the result, the effect at its observation boundary, or the absence of
  an effect. Which of those matters depends on the contract.
- Test rejection when it has a requirement of its own: a particular error,
  no partial write, an unchanged balance, or ability to retry. Check these
  only where promised; a rejection that consumes a one-time credential may
  intentionally change state.
- Derive expectations from the specification or a small hand-worked example,
  not from the production function or a second copy of its algorithm. A check
  should fail when an implementation violates the requirement, not merely when
  a private method is rearranged.
- Use literals or typed named case rows for boundary examples. Add a property
  when a rule should hold across many inputs; keep a named regression when a
  specific boundary deserves an exact selector and a readable failure. When
  order matters, [generate the next legal action](controlled-stateful-testing.md)
  and check its effect before choosing another.

| Scenario | Poor evidence | Better evidence |
| --- | --- | --- |
| Reservation exceeds stock | Assert only that some exception occurred. | Expect the documented rejection, read back the unchanged stock, then reserve the remaining stock and read back zero. |
| Payment request times out | Assert the mock was called twice. | With a controlled transport, retry the same idempotency key and check that one charge exists and the retry returns the original receipt. |
| Permissions are revoked | Check that the permission set is nonempty or compare a full response snapshot. | Compare the exact set when extra grants are forbidden. Check only a specified subset when unrelated grants are allowed. |
| An async consumer accepts a message | Sleep and assert its task is still running. | Wait on the consumer's acknowledgment or documented completion signal and read back the delivered message. Stop and join owned work. |

Print `snektest --example basic` for the reservation example. A mere
`ValueError` check would pass if the implementation decremented stock before
raising; the stock check rules that out. A valid follow-up tests that the
resource still works, not just that one field retained its value.

## Keep responsibilities visible

**The test** owns the scenario, action, and expected outcome. Keep assertions
in the body and expected data in the body or a typed case row. Group checks
when they establish one behavior; split unrelated requirements so the first
failure does not conceal them. Use a short sequence when the requirement is
itself a sequence, such as reject → observe → retry.

**Fixtures** own resources and lifetime. Call or await them where needed.
Default to fresh mutable state per call. When setup is expensive, a broader
fixture can lend a server or connection factory while each test gets a fresh
record, transaction, or namespace. A rollback is useful for isolation but
cannot prove visibility after commit; test commit through a separate reader
when other clients must see it. Avoid order dependence and global mutation.
Resource finalizers are for cleanup; assert a cleanup guarantee in the body by
exiting the relevant application context there and observing what changed.

**Helpers** can return typed observations: e.g. read a receipt, list recorded
charges, or collect an outcome from a service. Share that observation first
when tests use it to answer different questions. Extract a domain comparison
when several tests genuinely mean the same thing (e.g. compare a charge's
amount, currency, and idempotency key). Accept actual and expected values
explicitly and report the differing field. Keep scenario-specific expectations
at the call site. A large helper that sets up, performs, and judges the
scenario saves lines but hides the proof and often weakens diagnostics.

## Choose the boundary and lifetime deliberately

An in-memory test gives quick, deterministic feedback on a policy. It cannot
establish serialization, transaction, transport, or cancellation semantics.
Use a real implementation at the boundary that matters, with disposable state.
A controlled fake can make failures deterministic at a dependency boundary;
it is not evidence that the actual dependency behaves the same way. Interaction
counts matter when the interaction itself is a contract, not as proxies for
unobserved effects.

An HTTP 500 alone may mean either the intended error or a crashed handler.
Check the error code or body the client relies on and the resulting state.
If the status is the only public distinction, a scoped `capture_logs` check
can expose an unexpected in-process handler exception. A logged exception
can also be part of a successful retry; don't treat every error log as a failure.

**Assert what must already be true before waiting for what should happen next.**
Check only facts established by the contract or a synchronization point.
For example, check the assigned revision as soon as publication returns. A
wrong revision can route the notification elsewhere, so waiting first can turn
that bug into a timeout. Still wait for the notification and check its contents.
Print `snektest --example async` to see both checks in one test.

When the result isn't known yet, wait for the operation, not the answer you
hope to see. Wait for the worker to report a retry, success, or terminal
failure, then check which occurred and, for a retry, its delay. Waiting only
for a two-second retry hides a terminal error or a 180-second delay behind a
timeout. See the [settlement benchmark](../benchmarks/settlement/README.md).
A successful worker exit still doesn't prove the application stored the right
result.

Synchronize on a real progress signal with a bounded wait, not a sleep. A
readiness signal proves readiness, not completion; yielding control proves
neither. Own background tasks and shut them down even on failure. An async
fixture's context belongs to its own task: yield a resource explicitly rather
than relying on a fixture's ContextVar mutation to reach a test. A runner
deadline is not a hard bound on blocking code, native shutdown, or an external
service.

Try the [integration cookbook](integration/README.md) to see these distinctions
in running code. A read on the still-open SQLite connection catches a premature
commit, and a published preview can have the wrong contents even when the
worker returns the right receipt.

## Design review: what Snektest checks

| Seam | Enforced or provided | Still the author's job |
| --- | --- | --- |
| Declarations | Collection checks callable shape and case IDs; typed signatures let an external checker check arguments. The runner requires terminal `None` after at most one native coroutine await. | Pick meaningful inputs and outcome names; annotations are not runtime value validation, and an empty body can pass. |
| Assertions | Native assertions in collected modules and explicit helpers produce failure diagnostics; exception checks can constrain the original type and text. | Choose a discriminating oracle and inspect effects and recovery. No assertion-count requirement or preferred assertion layout is enforced. |
| Fixtures and async work | The registry enforces scope dependencies and manages teardown; the runner detects supported patterns of abandoned work. | Isolate mutable state, await work, and design teardown that can actually finish. Managed scope is not a Python borrow checker or a sandbox. |
| Selection and reporting | Exact case selectors, distinct outcomes, and diagnostics make a failure reproducible under comparable inputs and environment. | Supply deterministic setup and choose what data is safe to expose. Reporting cannot guarantee external reproducibility or redact secrets. |

Sync and async tests, direct typed fixtures, named cases, assertions, strict
outcomes, and exact reruns are core. The first-class Hypothesis integration
adds generated inputs and shrinking. Optional integrations address specific
needs: Schemathesis for OpenAPI and GraphQL contract checks, Trio for an
alternative async backend, AnyIO for supported async resource patterns, and ty
for static checks (including `@test_typing` with the typing extra). Contract
generation does not prove business rules or replace a targeted recovery
test. The Library Skill, built-in guide, and examples teach these choices;
they neither configure downstream projects nor turn the philosophy into a
runtime linter. No API additions are required to follow it.

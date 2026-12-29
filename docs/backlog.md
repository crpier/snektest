# Snektest follow-ups

These are the open questions and deferred work from the breaking-change redesign. They are not release commitments or prerequisites for the next feature. GitHub issues own detailed proposals and assignments; this index records what would make each item worth picking up again.

## Release and reliability checks

For the reporting fixes, interruption policy, dispatch and cleanup changes, see the [internal architecture review](architecture-review.md).

- **CI time budget.** Measure the complete release gate on the supported runners. The two test passes alone have exceeded the workflow's 15-minute limit locally. Check the slowest phases and runner variance before changing the timeout or splitting jobs. Preserve coverage, forced-lazy execution and independent artifact tests.
- **Native Windows checks.** Exercise copy-pasted `Rerun:` and `Replay order:` commands under PowerShell, including spaces, quotes and bracketed case IDs. Verify local debugger behavior and Library Skill installation with and without symlink support. A copied skill needs an explicit refresh after updates.
- **SQLite worker shutdown.** Recheck the `aiosqlite` 0.22.1 close/worker-exit race when upgrading. Compare repeated downstream runs with a genuine leaked-thread control. Don't exempt threads by name or weaken leak detection to accommodate a driver race.

## Downstream experience

- **Agent authoring and maintenance.** [#124](https://github.com/crpier/snektest/issues/124) tracks the brownfield benchmark preflight. When a new study is approved, use the [recommended experience](../benchmarks/README.md#what-counts-as-a-candidate) by default and freeze guidance before held-out tasks. Distinguish discovery, actual use, and better tests. Measure defect detection, preservation of existing expectations, typing, attempts, elapsed time, tokens and cost. Use matched guidance or a plain control to answer narrower questions.
- **First run and integration examples.** The [public surface review](public-surface.md) records the first-run and exact-rerun checks. The [cookbook](integration/README.md) covers HTTP rejection and truncated uploads, SQLite rollback and queued previews. It uses a fresh connection per request; retain a client across requests only when testing client state or connection reuse. A lost reply *after* commit still calls for a separate idempotency test.
- **Editor integration.** The [Neovim prototype](../benchmarks/editor_loop/README.md) uses public `collect()` plus Python source spans and the real CLI. Revisit structured source ranges if another consumer needs them. Don't parse console output or cache executable plans.
- **Failure diagnostics.** A blank `AssertionError` in support and in application code produced the same diagnostic shape; use the last traceback location rather than guessing intent. Revisit only if users still cannot distinguish these after the [assertion guidance](guides/assertions.md#assertions-reference). For intentional HTTP failures, verify the error contract and use scoped log checks when necessary.
- **Async observation limits.** The [green-run audit](../benchmarks/green_runs/README.md) reproduces failures transferred to separate futures. Revisit tracking only with a way to distinguish ignored outcomes from intentionally retrieved ones. The [callback controls](../benchmarks/green_runs/callbacks/README.md) show why a loop notification is not sufficient evidence. Keep static checking for discarded coroutines.

- **Resource ownership.** The [isolation and process experiments](resource-ownership.md) distinguish detection from cleanup. Revisit synchronous fixture token resets separately from case isolation: a token needs its original context, while moving setup into a private context changes what consumers see.

## Separate feature proposals

- [#125 — Controlled async stateful testing](https://github.com/crpier/snektest/issues/125). Start with the [existing `st.data()` pattern](controlled-stateful-testing.md). The initial experiments did not justify a public gate or scheduler. See the [controlled-delivery results](../benchmarks/controlled-delivery.md) and [interface audit](interface-audit.md) for what would justify revisiting these decisions:
  - [#129 — Per-example resource isolation](https://github.com/crpier/snektest/issues/129). Prefer explicit per-attempt contexts; switching fixture lifetimes is not planned.
  - [#130 — Failure traces and replay guidance](https://github.com/crpier/snektest/issues/130). Keep labelled draws, short effect notes and pinned regressions. Revisit large-note truncation separately.
- [#127 — Order-dependent failure minimization](https://github.com/crpier/snektest/issues/127). **Explicitly deferred.** The investigation and acceptance criteria are in the issue. Use `Replay order:` today. Matching diagnostics alone cannot establish a common cause, and fresh subprocesses do not reset external state.
- [#91 — Opt-in retries and Windows schema flakiness](https://github.com/crpier/snektest/issues/91). Open proposal, not an accepted default. Isolate the source of flakiness before deciding whether a retry facility belongs in the framework. Keep ordinary runs deterministic and failures visible.

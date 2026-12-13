---
name: snektest
description: Write, maintain, review, or debug Python tests in projects using Snektest.
---

# Snektest

1. **Inspect the project first.** Read its test instructions, configuration, and nearby tests. Use its installed Snektest launcher (for example, `uv run snektest`). If you need the basics or a topic index, run `snektest --agent-docs` through that launcher. Fetch only the relevant topic or example, using the installed version's call shapes:
   - Choosing what to test or reviewing coverage: `--agent-docs philosophy`.
   - Assertions and exceptions: `--agent-docs assertions`, `--example basic`.
   - Named cases: `--agent-docs cases`, `--example parametrize`.
   - Setup and cleanup: `--agent-docs fixtures`; for rollback and partial setup, `--example transactions`.
   - Async coordination and deadlines: `--agent-docs async`.
   - Generated inputs and shrinking: `--agent-docs properties`, `--example async`.
   - When behavior depends on action order or delayed work: `--agent-docs stateful`, `--example stateful`. Start just before the order matters. Reset state inside each example; fixture teardown waits for the whole property.
   - Collection and replay: `--agent-docs cli`; result and teardown diagnostics: `--agent-docs reports`.
   - For other features, use the topic index or `--examples`.

2. **Make the contract visible.** Share setup and typed observations, not the verdict. Have helpers return the values the test needs and compare them to explicit expectations in the test body. Check what callers rely on: the stored result, emitted event, or nothing written on rejection. Where recovery is part of the contract, check that the next valid operation works. Give named cases stable IDs and immutable inputs; create mutable state per test or case.

3. **Own the lifetime.** Call fixtures directly and await async fixtures. Each function-fixture call runs setup again; bind the result once to share it within a test. Put cleanup with the resource owner and protect partial setup. In concurrent tests, coordinate on readiness or completion signals rather than sleeps. Await tasks or cancel and await them before their owner exits.

4. **Preserve the signal.** When safe, reproduce with `Rerun:` in the same environment. For an order-dependent failure use `Replay order:` instead. Distinguish collection, body, and teardown failures before editing. Inspect the observed value against the intended contract; don't weaken expectations to get green. For a regression, show the targeted test fails for the intended reason before the fix and passes after it.

5. **Verify narrowly first.** Follow the project's validation limits. When permitted, preview new selectors with `--collect-only`, run the exact case, then run relevant type and test checks. Report what ran and what remains unchecked.

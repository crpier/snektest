---
name: snektest
description: Write, maintain, review, or debug Python tests in projects using classic Snektest.
---

# Snektest (classic API)

1. **Start from the contract.** Read the specification and public interface.
   Use the [classic call shapes](../../../GUIDE.md) for `@test(...)`, named
   `Param` rows, fixture acquisition through `load_fixture`, and assertion
   helpers. For worked examples, print `./snektest --example basic`,
   `parametrize` for case tables, or `fixtures` for setup and teardown.
   `./snektest --agent-docs` prints the full classic guide.
2. **Make the proof visible.** Use independent cases and explicit expectations
   derived from the contract. Share setup and typed observations, not the
   verdict. Check observable results, effects, and recovery where promised.
   Use assertion helpers rather than native `assert` on this candidate.
3. **Own the lifetime.** Put cleanup with the fixture that acquired the
   resource and protect partial setup. For concurrent work, wait on a signal
   with a deadline. Await tasks or cancel and await them before their owner
   exits, even when assertions fail.
4. **Preserve the signal.** Run `./check` within the author budget. Separate
   typing, setup, body, and teardown failures before editing; don't weaken an
   expectation just to get green.

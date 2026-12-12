# pool — maintenance

| Suite | Rating | Maintenance review |
|---|---|---|
| A | **4/5** | Typed contexts communicate scope clearly, and `blocked_contender` handles cleanup well. `AsyncExitStack` and two separate leasing mechanisms complicate ownership. |
| B | **3/5** | Explicit fixture dependencies, but repeated tuple annotations and cancellation boilerplate obscure intent. The cancellation test lacks cleanup if coordination times out. |
| C | **4/5** | Clear typed fixture injection and concise assertions. Unused `connection` parameters conceal their behavioral purpose, and reuse is tested separately from cancellation. |
| D | **5/5** | Direct fixture calls and `Lease.return_to_pool()` make ownership explicit. The contender helper centralizes lifecycle management without hiding important assertions. |
| E | **3/5** | Named `Lease` improves readability over tuples, but mutating `current.connection` after release risks double release if reacquisition fails. Cleanup is repetitive. |
| F | **1/5** | Simple fixture calls cannot compensate for ownership conflicts: two tests manually release fixture-owned connections that teardown releases again. |
| G | **5/5** | Typed dataclass and idempotent `give_back()` establish clear ownership. `waiting_acquire` handles successful and cancelled contenders consistently, though shielding adds ceremony. |
| H | **3/5** | Direct fixture access is readable, but nullable connection state forces defensive checks and requires tests to understand the fixture’s teardown protocol. |
| I | **2/5** | Explicit loading makes dependencies traceable, but suppressing `"not leased"` during teardown masks ownership mistakes. Replacement connections lack failure-safe cleanup. |
| J | **3/5** | Consistent fixture loading and cancellation assertions, but `list[Connection]` encodes an implicit ownership protocol through `clear()` and `append()` rather than named operations. |
| K | **1/5** | Typed contexts are undermined by redundant plumbing, repeated double releases, and a test closing the session-owned pool. Ownership boundaries are unreliable. |
| L | **3/5** | Typed injection is straightforward, but the cancellation test bypasses the lease fixture, introduces manual bookkeeping, and leaves replacement cleanup vulnerable to assertion failure. |
| M | **3/5** | Scope annotations and explicit dependencies are clear. Repeated contender cleanup and redundant `isinstance` assertions dilute intent; cancellation and subsequent reuse remain disconnected. |
| N | **4/5** | Excellent bounded coordination and failure-safe cleanup. String-based fixture activation and nested `AsyncExitStack` lifetimes make ownership less immediately apparent. |
| O | **5/5** | Strong typed ownership, idempotent release, and self-cleaning contenders. The successor check explicitly demonstrates cancellation preserves exclusivity and permits fresh reuse. |

**My picks: D and O.**

- **D** has the clearest everyday extension model: acquire a typed lease, exercise behavior, and let centralized cleanup handle failure paths.
- **O** offers the strongest reusable concurrency-testing pattern. Its helpers support precise lifecycle assertions without requiring each new test to manage task and connection cleanup independently.

## Key (withheld until after review)

- A: context/sol
- B: plan/luna
- C: pytest/terra
- D: direct/sol
- E: plan/terra
- F: direct/luna
- G: plan/sol
- H: direct/terra
- I: classic/luna
- J: classic/terra
- K: context/luna
- L: pytest/luna
- M: context/terra
- N: pytest/sol
- O: classic/sol

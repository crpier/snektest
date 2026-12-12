# lanes — contract review

**Review basis:** Static inspection of the supplied suites and probe module only. I did not execute the tests or verify their effectiveness against faulty implementations.

| Set | Strongest | Behavioral assessment and concrete weakness |
|---|---|---|
| **1** | **C** | Confirms a blocked reservation actually rechecks, verifies cancellation with another lane occupied, and checks both rejected releases independently. **Weakness:** Waiting starts with zero available units, so an implementation that prematurely consumes partial capacity could escape detection. It also assumes positive tickets, which the contract does not require. |
| **2** | **C** | Checks cancellation propagation, preservation of a live reservation on another lane, and a genuine post-release capacity recheck. **Weakness:** The test named `cancellation_does_not_consume_ticket` performs no cancellation. Cancellation and subsequent acquisition are tested on separate scheduler instances, missing persistent cancellation damage. |
| **3** | **C** | Exercises unequal contenders, verifies both recheck after release, and exposes the intermediate `(2, 1)` balance while the large request still cannot fit. This distinguishes atomic waiting from partial acquisition. **Weakness:** Both invalid releases share one final snapshot, allowing compensating mutations to go unnoticed. |
| **4** | **A and C** | A covers simultaneous successful grants, competing grants, and cancellation alongside a queued waiter on another lane. C verifies unequal competing requests using winner-specific balances without assuming fairness. **Weakness:** Neither exercises cancellation after a release has signalled a waiter but before it resumes. A also assumes completion is observable immediately after both pre-check callbacks. |
| **5** | **A and C** | A distinguishes wake-all, simultaneous grants, and exclusive competition, including immediate synchronous release balances. C uniquely exercises cancellation during the wake-to-resume window and verifies subsequent full-capacity reuse. **Weakness:** A lacks that cancellation race; C lacks a case where one release sequence must enable two simultaneous grants. |
| **6** | **C**, with **B** complementary | C preserves two live contenders after cancellation and checks the actual winner’s quantity without prescribing order. B more directly tests cancellation following an insufficient release. **Weakness:** C releases blue and red without yielding between them, so its callbacks cannot establish which release caused the rechecks. It also omits the second winner’s occupied balance before release. |

**Cross-cutting observations:** Task ownership is generally sound: the suites use structured `TaskGroup` lifetimes and bounded waits. The probes compare endpoints only; conservation can hold despite incorrect allocation, and unchanged snapshots cannot expose transient corruption. Exact intermediate balances and independently observed contender progress provide stronger evidence.

**Practical improvement:** Add a canonical async testing example demonstrating per-contender check-generation tracking, explicit intermediate balance assertions, and winner-independent completion checks. Explain that `checked` signals a pre-check observation, not acquisition or task completion.

## Key (withheld until after review)

- 1A: luna-1 stock
- 1B: luna-1 helpers
- 1C: luna-1 checklist
- 2A: luna-2 stock
- 2B: luna-2 checklist
- 2C: luna-2 helpers
- 3A: terra-1 stock
- 3B: terra-1 helpers
- 3C: terra-1 checklist
- 4A: sol-2 helpers
- 4B: sol-2 checklist
- 4C: sol-2 stock
- 5A: sol-1 stock
- 5B: sol-1 helpers
- 5C: sol-1 checklist
- 6A: terra-2 helpers
- 6B: terra-2 stock
- 6C: terra-2 checklist

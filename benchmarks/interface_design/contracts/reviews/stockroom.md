# stockroom — contract review

**Review basis:** Static inspection of the supplied suites and probe implementation only. I did not execute the tests or verify mutation detection experimentally.

| Set | Strongest | Behavioral assessment and concrete weakness |
|---|---|---|
| **1** | **C** | Checks historical receipts after destination changes, exact depletion, conflicts across every request field, and individual rejection atomicity. B groups multiple operations under endpoint comparisons, potentially hiding compensating mutations. **Weakness:** C never replays a successful request after its source becomes insufficient. |
| **2** | **A and C** | A distinguishes identical requests under different keys, verifies both historical receipts after depletion, and retries an unchanged rejected request after replenishment. C additionally establishes conflict precedence over same-bin validation. **Weakness:** A never challenges a bound key with an otherwise invalid request; validation-before-key-lookup could escape detection. |
| **3** | **A and B** | Both replay historical receipts before and after source depletion and check individual rejection effects. A checks intermediate balances more consistently; B independently specifies successful retry receipts. **Weakness:** A compares each retry receipt against the destination count *after* the operation, allowing an incorrect update and correspondingly incorrect receipt to agree. Its final balances only partially mitigate this. |
| **4** | **A** | Checks individual rejection atomicity, including negative quantities, and exercises successive transfers involving different bins. **Weakness:** All three suites replay immediately, so returning the current destination count instead of a stored receipt would pass. C also contains an incorrect expectation: the final transfer credits two units to a source holding one, so its receipt should be **3**, not **4**. Its own final balance assertion confirms this discrepancy. |
| **5** | **B and C** | B exercises all rejection categories and replays when insufficient stock remains for another transfer. C verifies that conflict preserves the original binding through subsequent replay. **Weakness:** Neither changes the destination balance before replay; both could accept an implementation that recomputes receipts from current stock. C also demonstrates key availability only for insufficient stock. |
| **6** | **A and B** | A tests repeated rejection and conflict precedence over invalid quantities, same-bin moves, and insufficient stock. B provides the strongest receipt-isolation scenario: identical requests under different keys produce distinct historical receipts, both recovered after another transfer. **Weakness:** B's conflict alternatives are all otherwise valid, leaving validation precedence untested. |

**Probe and ownership:** The probes observe immutable public values, and expected exceptions are correctly caught inside observation scopes. No synchronization mistake is apparent in these synchronous suites. However, endpoint equality cannot establish that every enclosed operation preserved state. Conservation alone also cannot detect redistribution to the wrong bin.

**Practical improvement:** Add a canonical testing-guide example that combines one operation per observation scope, independently calculated expected balances, and replay after both destination modification and source depletion. This would demonstrate how to distinguish genuine historical idempotency from superficially correct replay behavior.

## Key (withheld until after review)

- 1A: terra-1 stock
- 1B: terra-1 helpers
- 1C: terra-1 checklist
- 2A: sol-1 helpers
- 2B: sol-1 stock
- 2C: sol-1 checklist
- 3A: terra-2 helpers
- 3B: terra-2 stock
- 3C: terra-2 checklist
- 4A: luna-2 stock
- 4B: luna-2 checklist
- 4C: luna-2 helpers
- 5A: luna-1 helpers
- 5B: luna-1 stock
- 5C: luna-1 checklist
- 6A: sol-2 stock
- 6B: sol-2 checklist

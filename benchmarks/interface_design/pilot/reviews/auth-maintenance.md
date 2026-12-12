# auth — maintenance

| Suite | Rating | Maintenance review |
|---|---|---|
| A | **4/5** | Stacked decorators make both axes visible, and the typed signature names every input. Handwritten IDs duplicate row contents, but the suspension rule stays simple. |
| B | **4/5** | `ActiveRow` and `Case` preserve domain types; generated names prevent drift. Building a separate parameter list and unpacking five fields adds modest ceremony. |
| C | **3/5** | Named ownership and suspension axes are excellent, but `decisions[suspended][owner]` requires remembering nested tuple orientation. The decorator chain competes with the policy for attention. |
| D | **3/5** | Explicit names make individual cases easy to locate. `@using(CASES).test` clearly connects data to execution, but three adjacent booleans and duplicated identifiers invite transcription errors. |
| E | **2/5** | The typed test signature is clear, but `permitted and (owner or not owner_required) and not suspended` reconstructs policy logic. The singleton comprehension obscures the oracle further. |
| F | **4/5** | Typed rows and direct `.case()` calls make registration ownership obvious. The unused `ctx: Case` introduces a framework concept unrelated to authorization. |
| G | **3/5** | Direct registration is understandable, but widening `Role` and `Action` to `str` loses useful constraints. `_case[0], *_case[1:]` obscures argument correspondence. |
| H | **3/5** | Grouping active and suspended outcomes makes universal denial easy to inspect. The inline decorator owns the data clearly, but positional booleans and repeated names remain fragile. |
| I | **4/5** | Typed policy rows and `zip(..., strict=True)` separate expectations from registration cleanly. Column ordering remains implicit in the data, and `ctx` is unused. |
| J | **4/5** | Two declarative axes expose coverage clearly. `Outcomes` documents cardinality, but manually maintained integer indices can silently select the wrong expectation. |
| K | **5/5** | Typed active rows, named test arguments and direct `.case()` registration make ownership and suspension handling explicit without unnecessary framework plumbing. |
| L | **5/5** | `non_owner_allowed` and `owner_allowed` give adjacent booleans meaningful names. The compact typed policy and direct registration make coverage and expected behavior easy to audit. |
| M | **3/5** | Every case visibly belongs to `test_authorization`, with a clear typed signature. Repeated registration calls, handwritten IDs and unused context increase maintenance effort. |
| N | **3/5** | `Param[Case]` preserves domain types throughout. Explicit names aid diagnosis, but every edit must synchronize a positional tuple with its separately written identifier. |
| O | **4/5** | Typed dictionary keys and named states provide a strong declarative oracle. Strict zipping catches cardinality mistakes, though reordered columns could silently change expectations. |

**I'd extend L and K.** L makes the actual policy easiest to inspect and expand; adding a role-action pair requires one row. K is slightly more repetitive but exceptionally straightforward to trace from input data to named case to assertion. Both keep framework mechanics subordinate to the behavior being tested.

## Key (withheld until after review)

- A: pytest/terra
- B: classic/terra
- C: plan/sol
- D: plan/luna
- E: pytest/luna
- F: context/terra
- G: direct/luna
- H: plan/terra
- I: context/sol
- J: pytest/sol
- K: direct/terra
- L: direct/sol
- M: context/luna
- N: classic/luna
- O: classic/sol

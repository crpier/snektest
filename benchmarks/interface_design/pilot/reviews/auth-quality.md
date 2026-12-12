# auth — quality

All 15 suites cover the complete 36-combination matrix with correct expected outcomes, descriptive case names, and one authorization call per case. None introduces mutable execution-time dependencies, fixture contamination, teardown obligations, or obvious nondeterminism.

| Suite | Rating | Evidence |
|---|---|---|
| A | **4/5** | `test_authorization` checks explicit, independently specified outcomes; all 36 `Param` names match their inputs. Manual duplication creates maintenance risk. |
| B | **5/5** | `POLICY` and `STATES` cleanly separate expectations from inputs; `zip(..., strict=True)` guards against mismatched column counts. |
| C | **4/5** | `test_authorization_matrix` uses explicit named rows with correct outcomes, including the editor deletion boundary. Repeated names and inputs could drift. |
| D | **5/5** | `POLICY.items()` crossed with `STATES` produces systematic coverage; strict zipping protects the independent decision table. |
| E | **4/5** | `_CASES` contains accurate explicit expectations; `.case(_case[0], *_case[1:])` registers each independently, though positional duplication invites transcription mistakes. |
| F | **5/5** | Stacked parameterization guarantees the 9×4 product; `is outcomes[outcome_index]` verifies both the decision and genuine boolean return type. |
| G | **5/5** | `active_cases` explicitly specifies all active decisions; paired `.case()` registrations systematically enforce suspension without reproducing role logic. |
| H | **5/5** | `ACTIVE` plus paired `Param` construction reliably covers both suspension states while deriving accurate names directly from inputs. |
| I | **5/5** | `rows` independently specifies active permissions; paired registrations cover every suspended counterpart with an unconditional denial. |
| J | **4/5** | Explicit `.case()` calls correctly distinguish every combination and expected result, but manually synchronized labels and arguments increase maintenance risk. |
| K | **5/5** | The 18×2 product and identity assertion are strong; `active_allowed and not suspended` expresses the universal suspension invariant without duplicating role decisions. |
| L | **5/5** | `ACTIVE_POLICY` makes ownership-sensitive decisions easy to audit; expanding ownership and suspension systematically prevents missing counterparts. |
| M | **5/5** | Named Cartesian axes guarantee 9×2×2 coverage; `decisions[suspended][owner]` selects independently recorded expectations without policy branching. |
| N | **3/5** | Strong identity assertion and complete coverage, but `permitted and (owner or not owner_required) and not suspended` reconstructs substantial authorization logic, weakening oracle independence. |
| O | **4/5** | Named `rows()` explicitly records all decisions, clearly separating active and suspended behavior; manually duplicated identifiers increase drift risk. |

**Most important common gap:** Twelve suites use `assert_eq` rather than boolean identity. Ordinary equality can accept `1` for `True` and `0` for `False`, potentially missing a return-type regression. F, K, and N explicitly guard against this.

## Key (withheld until after review)

- A: classic/luna
- B: context/sol
- C: plan/luna
- D: classic/sol
- E: direct/luna
- F: pytest/sol
- G: direct/terra
- H: classic/terra
- I: context/terra
- J: context/luna
- K: pytest/terra
- L: direct/sol
- M: plan/sol
- N: pytest/luna
- O: plan/terra

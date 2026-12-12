# auth — oracle review

All nine suites check the externally visible return value of `authorize` against independently supplied expectations. None merely tests helper state, compares the subject with itself, or reproduces the complete implementation decision tree.

**A — Strong.** `test_authorize` directly compares the result with a literal expected value. The contrasting `editor_delete_other_active` and `editor_delete_owner_active` rows catch an incorrect ownership rule. Manual enumeration risks duplicate inputs under distinct names, although none is apparent here.

**B — Strong.** `not suspended and (role, action, owner) in ALLOWED_ACTIVE` uses an independent allowlist. It catches unauthorized viewer writes and suspended-admin access. The suspension condition mirrors one implementation rule, but the permission oracle is declarative.

**C — Strong.** `test_authorize` uses explicit active expectations and generates suspended counterparts with literal `False`. This catches suspension bypasses without consulting the implementation. Omitting an `ACTIVE` row would silently remove both corresponding cases.

**D — Strong.** `action in ACTIVE_PERMISSIONS[role, owner]` expresses permissions as sets of permitted actions. It would catch editors losing write access to others’ items. The suspension guard duplicates a simple specification rule, not the decision tree.

**E — Strong.** `decisions[suspended][owner]` selects independently recorded outcomes. It distinguishes ownership-sensitive deletion correctly. The nested positional encoding makes accidental column transposition a maintenance risk.

**F — Strong.** `test_authorization_matrix` compares directly against literal outcomes. Grouping all four ownership/suspension states together makes exceptions and missing combinations particularly easy to audit.

**G — Strong.** `zip(STATES, decisions, strict=True)` associates explicit outcomes with named states and rejects unequal lengths. It cannot detect incorrectly reordered columns, but the authorization check itself is independent.

**H — Strong.** `EXPECTED[role, action][2 * int(owner) + int(suspended)]` is a table lookup, not authorization logic. The arithmetic introduces unnecessary indexing risk, although the supplied ordering is consistent.

**I — Strong.** `test_authorization` checks explicit expected results with descriptive parameter names. Like A and F, manually maintained names could diverge from their inputs.

**Shared blind spot:** Equality permits integer `0` and `1` in place of boolean results under ordinary Python equality, potentially missing a return-type regression. No incorrect Boolean decision appears uncovered by the supplied matrices.

**Strongest oracle: F.** Its explicit, grouped truth table minimizes computational assumptions, makes every required decision directly auditable, and keeps failures attributable to individual combinations.

## Key (withheld until after review)

- A: plan/terra
- B: hybrid/luna
- C: classic/terra
- D: hybrid/sol
- E: plan/sol
- F: plan/luna
- G: classic/sol
- H: hybrid/terra
- I: classic/luna

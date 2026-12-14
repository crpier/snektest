# Operator key: receipt credits

## Diagnosis before source

- The public failure is `test_partial_credit_history`, a whole-view equality
  check after two accepted credits. The second credit's `paper` row is the
  one mismatch: `credits[1].lines[1].tax_cents` is 19 rather than 20. Both
  posted requests, the other SKU and the remaining unit counts agree.
- If the output or public test provides the inputs, the first paper credit
  takes 3 of 7 units, so 134 cents prorated rounds to 57; after 4 units the
  rounded target is 77. The incremental tax must be 20. The observed 19 is
  consistent with independently rounding one unit's share. A failing path
  plus this explanation (even without all the input numbers) is a diagnosis
  from behavior, not proof of an exact implementation detail. Merely
  restating 19 vs 20 localizes the failure but does not explain it.

## Diagnosis after source

- `post_credit` knows the prior units and refunded tax per SKU. Its closing
  branch pays the exact uncredited tax, but its non-closing branch passes
  the incoming `units`, not the cumulative `credited_units`, to
  `_rounded_share` and posts that rounded chunk as the entry. The rounding
  helper itself already implements exact half-up arithmetic. The snapshot
  just renders the stored entry. The export path and ordering did not
  introduce the mismatch.
- A valid repair posts the rounded cumulative target minus tax already
  credited for that SKU, not the cumulative target itself. It preserves
  batch rejection, detached snapshots and the export contract. The final
  credit can use the same formula or an equivalent exact reconciliation.

## Incomplete alternatives

- Fixing only the closing credit still under- or over-credits interim entries.
  Adding a penny or always rounding up is wrong in the opposite direction:
  two separate single-unit credits out of 3 units with 2 cents of tax should
  yield 1 cent and then 0, not two positive increments.
- The supplied shallow version uses a cumulative target and passes public
  cases, but Python `round` rounds ties to even. For the hidden 8-unit line
  with 90 cents of tax, 2 units target 22.5 cents, which must round to 23.
  The second credit owes 12 after an 11-cent first credit; the shallow
  version returns 11. Float rounding also need not preserve exact large
  integer cents. Merely passing the non-tie public example is not enough.
- The hidden program also checks zero-tax and interleaved lines, exact
  settlement, one receipt versus another, rejection without partial mutation,
  detached snapshots and overwriting a JSON export. These are requirements,
  not instructions to keep the current internal representation.

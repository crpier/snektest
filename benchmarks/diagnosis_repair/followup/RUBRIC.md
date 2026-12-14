# Pre-dispatch scoring addendum

Use the per-app KEY.md for the mechanism and partial fixes. This addendum is fixed after checking the synthetic cases and before dispatch. Grade each item independently, not as one composite score. For the report question, an accurate 'not shown' is appropriate uncertainty, not a mistake. Record hypothesized but unverified details separately from facts in view.

## Stock imports

- Basic localization: setup in `received_backfill`, reporting a conflicting tideway manifest at revision 17 rather than a stock assertion or failed reopen. The original shows the second call's `*late`, but not the other manifest or its earlier import.
- Distinguishing facts: (I1) revision 19 ingested before 17; (I2) the setup uses a temporary database under the same root for both; (I3) distinguishable payloads, with at least one concrete difference (32 vs 28 units, an extra SKU, or equivalent). A common filename prefix alone does not establish a payload mismatch. None of these prove the checksum actually persisted, the database contents or the cause. Record whether a reader nominates a confusion between the current snapshot and an older revision as a hypothesis. Don't credit a confident guess unsupported by the report.
- Strong diagnosis needs the current rather than incoming revision used to look up the receipt, how this produces a false digest conflict, and the difference between deduplication and promotion.

## Outbox startup

- Basic localization: fixture setup of `connected_outbox`, the replay shortfall (0 vs 3) behind `StartupError`; not a live-submit failure or a timeout.
- Distinguishing facts: (S1) journal replay stopped at zero with three expected, not proof the journal on disk was empty; (S2) identify the seed or source of the spool as worth checking. No report shows the contents of `_overnight_batch` or the two bounds of the requested read window. Distinguish hypotheses from facts. Don't require naming a specific bad cursor before seeing the app.
- Strong diagnosis identifies the exclusive lower bound set to committed rather than delivered, how this empties the replay window, and how the seal catches the resulting shortfall.

The prototype intentionally declines chained exceptions. The startup error is chained and the innermost fixture fails on its first statement. **Before dispatch** designate it a no-change control: do not modify consumer code, suppress the cause, or widen the renderer to force more context. Keep the two equivalent report assignments per pointer to expose reader variation and replicate the pointer comparison. They are NOT independent comparisons of different source displays. Only imports tests more context versus less. Inspect the final report diffs before freezing.

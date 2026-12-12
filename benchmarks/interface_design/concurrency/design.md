# Concurrency round — plan fixed before author dispatch

Four arms with stock Snektest and a common short asyncio guide. Baseline
gets no worked example. Example adds a worked printing example with
TaskGroup. Managed and Behavior add a similar example and instructions
with a typed task wrapper or an assertion on entry. None of the four
problems or hidden changes involve printing. Comparing a prototype to
Example is more informative than comparing it to Baseline alone.

- 12 matched blocks: four public subjects × three models, each with
  four fresh authors, medium thinking. Seeded shuffled block and arm order.
  Keep each block in a single batch. Same prompt and allowance of one optional
  revision. No retries by the coordinator. Keep assigned arms even for agents
  ignoring a helper. Analyze attempted adoption by probe import separately.
- New problems: one-slot mailbox, manual-clock limiter, reader/writer lock,
  single-flight cache. Three single-fault implementations per problem,
  including one affecting cancellation in each. Validate all with independent
  positive controls. No model sees faults or controls.
- Primary per submission: number (0–3) of faults producing an isolated assertion.
  A valid suite must pass two full reference runs, have stable selector order
  and at least two distinct cases, and pass each selector alone. Invalid suites
  get zero. Measure strict typing separately. Run faults against individual
  selectors in fresh processes, stopping at the first qualifying witness.
  Require a recorded hit in that process, original selector, and direct
  Snektest assertion or a nonempty group with only such leaves. No credit for
  incidental errors, timeout, collection or teardown alone. Count timed-out,
  unreached and green-on-fault outcomes separately. Do not rank timeouts as
  assertions. Tests should use explicit synchronization; being pending at a
  checkpoint only proves a point-in-time fact.
- Secondary: first check (ty + run), final strict ty, median lines, all-fault
  suites and individual task/model results. Report paired score changes against
  Example with exact two-sided sign tests, ignoring ties. Exploratory and
  unadjusted; faults within a submission are not independent. One sample per
  cell. Fresh reviewers see only code, specifications and labels randomized
  within each block, not prompts, model names, hypotheses or results.
- No changes to the production API. Store all submissions, failures, guides,
  reviewer keys and results. Check for replay drift.

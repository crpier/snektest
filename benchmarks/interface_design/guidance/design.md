# Paired guide study — analysis plan

Freeze the assignments, prompts, outcomes and probes before asking any authors.
No rerolls. No control from an earlier round. Compare two examples using the same
list, operations and assertions in a different order with different guidance.
The behavior example moves public state checks and a successful operation after
the rejection. This tests that combined change, not the independent effect
of any sentence. No change to the tested interface.

- 18 matched pairs: pool and repository × Classic, Plan, Hybrid × Sol, Luna,
  Terra. One fresh session per arm per pair; independent calls at medium
  thinking. Seeded shuffled pair order, both arms in the same dispatch batch,
  randomized order within pairs. Opaque job numbers; no arm in the author
  prompt. Same author, subject and assignment templates as the pilot.
- Primary outcome per session: 0–2 targeted faults producing an assertion
  verified in isolation by the existing Trial.probe rules. Both pool faults
  grant an extra permit while preserving the rejection (after cancellation or
  foreign release). Repository faults after a duplicate: silently drop the next
  successful insert or silently lose the existing row on the next successful
  insert. The latter requires testing both identities *after* the new write.
  No credit for failing to reach a fault, collection, errors, timeouts, teardown
  alone or assertions that fail only in the full suite.
- Count all assignments. A suite failing either of two reference runs,
  selector stability, required import or the instrumented audit scores zero.
  Report strict ty independently. Also show pairs with two valid suites to
  distinguish efficacy from authoring failures. Report total detections, paired
  wins/ties/losses and an exact two-sided paired sign test (drop ties; the two
  faults are not independent samples). One trial per cell and repeated model
  families limit generalization. Show pool/repository and model breakdowns as
  exploratory only. Secondary outcomes: first check, final usability, suite
  length, changed-path reach and failure categories.
- Fresh reviewers compare paired submissions without the examples, arm names,
  run results or analysis. Use these to explain mechanisms, not to change
  measured scores. Keep syntax mistakes and failed submissions in the archive.

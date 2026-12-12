# Maintenance benchmark — fixed before maintainer dispatch

Decide the recommended static case layout in the breaking-change draft.
Measure editing existing tests, not authoring the most tests or mutations.
Do not infer human reading speed from model generation time.

Three layouts: typed call registration after the test (Below), a positional
tuple table above the signature (Table, written as row(id, ...)), and the
same table with explicit keyword fields in a named record (Record).
All use one runner, same 36 selectors, data, declaration order, assertion,
logic and runner adapter per task. Below labels the trailing booleans and
expectation; Table is positional; Record names all fields. These are
realistic packages, not an isolated causal test of vertical ordering.

Two tasks: a real CI regression after a shipping policy change, requiring
a focused reproduction, diagnosis, general repair and additional regression
row; and a green access-policy edit starting from inputs with no ID,
requiring an isolated run of the right example before and after a change.
Three adjacent tests reuse IDs, often with spaces. Frozen expectations and
an independent fee boundary matrix guard against fixing the one example
or weakening coverage. Do not repair author failures.

Two tooling conditions replicated for every layout: ordinary Snektest
output and selector reruns; or the same plus a source-row link and shell
rerun in failures, with file:line targeting of literal rows. All have
collect-only. Measure tooling separately from syntax. No automatic value
repr. The line resolver is deliberately limited to these static shapes.

36 fresh maintainers: 2 tasks × 2 tools × 3 models × 3 layouts; seed 93017
shuffles blocks and layouts. Keep each block in one batch, medium thinking,
same tools/instructions and budgets. No retries. Missing jobs are absent
from matched blocks, not scores of zero. Include failed submissions.
Time from ./start to first focused attempt is descriptive only: scheduling,
network and model speed are not human cognition. No wall-clock ranking.

Primary outcome is a complete maintenance task, all gates required:
1. First body execution before edits runs exactly the target selector and
   nothing else; collecting first is fine. Verify actual emitted selector,
   original result and source snapshots, not the author's claim.
2. Diagnosis before edited validation gives the original declaration line,
   test, ID, exact input bindings and expected/actual values (including
   JSON types). Read explanation separately, no keyword scoring.
3. Requested change only: keep prior cases/bodies intact except the one
   requested replacement or addition. Run final strict ty, whole module,
   isolated original target, and new selector if applicable. Fee addition
   must independently fail by assertion on the original broken code.
4. Maintainer actually reran the right cases alone after editing and
   ran a green final check. Four ./snek and two ./check calls maximum.

Tie breakers, in order: correct diagnosis count, correct first focused
execution count, then independent blind maintenance preference (first
choice votes split equally for ties; one fresh review per author model,
with labels rotated and scores withheld). Prefer a smaller deterministic
source span between row, signature and assertion on a remaining tie.
Avoid relying on span alone: test navigation from both the failure and
the named case; separately check precise type error localization.
Report completion, individual gates and matched comparisons. Treat small
differences as provisional, not proof. Only recommend layouts passing
the static and runtime correctness controls. If all measures tie, keep
the draft. Preserve negative results and distinguish untested features.

Controls: compare all selectors, full runs and isolated reruns across
layouts. Verify every literal line target, reject ambiguous/non-row
targets, test wrong type in a late argument, missing arguments and
duplicate IDs. Calibrate scoring with the true repair, broad rerun,
wrong row and a one-off repair. No public Snektest changes.

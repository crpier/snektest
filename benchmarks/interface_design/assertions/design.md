# Assertion interface benchmark — plan before scoring

Choose a recommendation for the design draft, not production behavior.
Cost of implementation is not a score. Separate the syntax people write,
what the checker sees, what happens at runtime, and what the CI log explains.

## Comparisons

1. Current assert_* helpers.
2. Typed expect(value) methods, no rewriting. Preserve narrowed values
   and check equality's expected argument against the observed type.
3. Python assert, with a focused compiler pass over the collected source.
   Keep the original operators and control flow, show bounded operands on
   direct comparisons. Don't try to capture arbitrary intermediate locals.
4. Mixed: Python assert for narrowing and predicates, rich helpers for
   comparisons. Test this without rewriting, using native assertion failures.

Control: replay the same pure assert sources without rewriting. Also run
the fixed diagnostic examples on real pytest, with its normal rewriting.
Use the same Snektest runner, strict ty and assert_raises across author
arms. Native assertion arms may not silently pass in optimized mode;
an explicit rejection is safe but less capable than actual execution.
Only test-module assertions are candidates. Never give an application
AssertionError the semantics of a failed test expectation for XFAIL.

## Author task

24 fresh independent maintainers, medium thinking. Two tasks × three
author models × four arms, seed 202765 shuffles blocks and layouts within
blocks. Each block dispatched together. No retries, retain incomplete
attempts, compare only full blocks if submissions missing. Strict ty plus
reference checks twice maximum. Freeze exact sources before scoring.
Two small consumer modules: optional/union narrowing and sync/async
effects, a domain error and data comparisons. Same public requirements,
not fixed assertion counts, no snapshots of the answer in the guides.

Primary author evidence: clean reference, strict ty, and each seeded fault
caught by a failing assertion (not a crash). Confirm the individual
selector on broken and healthy code. Report all-fault suites, first checks,
and source size secondarily. Retain bad tests as zeros. Do not select by
typing success or brevity alone. Separately use paired static edits
(including legitimate heterogeneous comparisons) to check diagnostic
quality independent of author choices.

## Diagnosing failures

Controlled failures: scalar call, nested collection, long bytes, membership,
identity/None, bounds, transformed arithmetic and a custom-message equality.
Compare the same observations and expectations. Favor idiomatic forms per
arm, including helpers' own diagnostics. An exact unknown value must be
recoverable, not just an expression or failure status. Give three fresh
readers per arm and control (one per author model, scores and answer keys
withheld) real CI reports, no implementation or runtime access. Require exact
JSON answers or null, check against frozen ground truth AND visible evidence.
Use different orders. Keep qualitative observations separate. Eight examples
per reader are repeated measurements, not 24 independent people.
Measure failures on both a local and worker CLI; a non-assertion error
or standalone message is not a substitute for an informative comparison.

## Decision rule

Gate on real semantic controls first: no skipped failure under -O, no extra
evaluation of user expressions, preserve short-circuiting, awaited and
chained computations, lazy messages, comparison/truth exceptions, and
no additional custom comparison/repr calls in rich equality diagnostics.
Include assertion-vs-application-error and expected-failure controls.
Keep native == distinct from the existing helper's !=. A control failure
means no unconditional recommendation for that implementation; record
and correct defects transparently, don't change the cases. A prototype
passing this limited gate is not proof of general equivalence.

Among eligible interfaces prefer more isolated detections. Within one
detection of the best and one clean suite of the most reliable eligible
arm, prefer better log diagnosis, then fewer accepted invalid static edits
without rejecting valid code, then first-check success, then fewer source
tokens. For **rewriting specifically**, require at least two additional
distinct diagnostic cases solved by a majority of readers vs unmodified
assert on the same statements, and no loss of isolated detections on
identical sources. Otherwise keep the stronger no-rewrite option. Check
whether any advantage survives comparing against the best non-rewriting
competitor rather than just bare assert. Report disagreements and
sensitivity; do not conclude significance from a small panel.

Never change production, its lint rules or its own test suite for this
experiment. Consumer files are staged separately. No recommendation
changes to exception contexts, benchmarks, memory or property decorators.

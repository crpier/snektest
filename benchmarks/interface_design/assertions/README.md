# Assertion interfaces: what does rewriting buy?

**Recommendation for the [draft](../breaking-change.md):** prefer Python
`assert` for ordinary checks in collected test modules, with bounded
comparison diagnostics. Keep explicit helpers, especially for shared
checks, exception contexts and existing comparison contracts. Do not copy
pytest's general expression tracing or remove the helpers on this evidence.
The difference is not better fault discovery. The compiler makes native
syntax competitive on diagnostics; native operators, **not** rewriting,
provide the typing advantage. This is a provisional design choice, not
a change to the package or this repository's test-writing rules.

[Decision rule and tasks](design.md) · [Frozen submissions](attempts/) ·
[Primary scores](results/results.json) · [Actual CI reports](results/logs.json) ·
[Reader answers](responses.json) · [Semantic controls](results/controls.json) ·
[Separate follow-up](extension.md)

## Primary comparison

24 independent consumer sessions, all submitted, plus 18 new readers.
Two tasks ([catalog](catalog/spec.md), [async queue](queue/spec.md)) ×
three models × four author interfaces, randomized within complete matched
blocks (seed 202765). Two batches of 12, no replacements. All first checks
and all final references passed strict ty and execution. Each author had two
checks maximum. Each submitted suite faced seven one-change defects. A
detection requires a failed assertion on the changed implementation, then
the exact same selector failing alone and passing alone on the reference.
An application error is not a detection. The mutated code is not type-checked:
some faults intentionally violate annotations (e.g. return 1 instead of True).

| Interface | Final cases | Detections | Median source tokens | CI answers | Invalid edits caught | Valid edits rejected |
|---|---:|---:|---:|---:|---:|---:|
| Current helpers | 20 | 42/42 | 399 | 21/24 | 0/4 | 0/6 |
| Typed `expect(x).equals(y)` | 19 | 42/42 | 446 | 21/24 | 3/4 | 2/6 |
| Native predicates + comparison helpers | 21 | 42/42 | 432.5 | 21/24 | 0/4 | 0/6 |
| Rewritten statements | 23 | 42/42 | 399.5 | 21/24 | 2/4 | 0/6 |
| Unmodified statements, same sources | 23 | 42/42 | 399.5 | 0/24 | same syntax | same syntax |
| Real pytest 9.2.0, rewritten | — | — | — | 24/24 | — | — |

The unmodified control is the same six statement suites replayed without
transformation, not six more authors. It classifies failures originating at
test assert statements using traceback locations, but doesn't recover
operands. Stock Snektest currently treats bare assertions as errors.
Pytest is an external diagnostic control only. Mixed uses the same helpers
as the helper arm for all eight comparison reports; its authors can narrow
in place with a native assertion. Identical reports aren't independent
diagnostic cases.

**Decision:** no separated author result. Rewriting met the minimum
benefit vs unmodified statements: readers recovered seven more distinct
values by majority, without losing any of the same suite's detections.
Against working alternatives the result was a tie on both detections and
diagnosis. The [static tiebreaker](results/static.json) therefore decides:
the statement arm caught invalid ordering and membership while accepting
all six valid controls. An integer compared for equality to text and an
unawaited coroutine compared for equality to an integer both escaped ty.
The fluent type parameter rejected both of those, but also valid int/float
and bytes/bytearray comparisons. Optional and isinstance narrowing worked
in all four arms. There was no meaningful code-size advantage over helpers.
These are tiny probes, not a population ranking. A different fluent typing
design or compiler policy could change the decision.

## Diagnosing a red build

Three fresh readers per interface/control, one per model, saw only real
CLI output and [eight questions](diagnosis.json) without the answers or
implementation. Order was rotated; model, response and rotation are in
[responses.json](responses.json). The reports themselves reveal the syntax.
Paths, trailing spaces and timings were normalized. [Scoring](results/readers.json)
requires the exact value and visible evidence, including hex-to-decimal
conversion or simple subtraction for pytest. Asking for an unknown output
is deliberate: a source line alone doesn't tell us what an async call
returned. This is not a benchmark of full root-cause analysis.

- Every first-pass compiler reader missed `0 <= usage() < 60`. The
  prototype only captured direct comparisons, not the failed link.
- Every helper reader missed the balance: `msg="month end"` intentionally
  replaces the value difference. Stock helpers did better on bounds.
- Real pytest explained all eight. Unmodified statements revealed none.
  The same reports in Snektest JSON had matching messages and selectors
  in local and two-worker runs.

## Separate follow-up, after seeing the ceiling

The [supplement](extension.md) did **not** change the primary protocol.
No author edits. An independent witness caught every additional defect.
On four new defects per task, [results](results/extra.json) were helpers
17/24, fluent 16/24, mixed 15/24, rewritten 14/24. Helpers beat rewritten
in two matched blocks and tied four. These are different authored
suites. In [job 06](attempts/06.json), a hand-written try/except raised
RuntimeError when the application stopped rejecting invalid input. That
is a red run, not a credited assertion; with assert_raises it could
have been a failure. This was the only error among the extra probes. In particular the compiler can't make a test try another quantity
or enqueue another item after a retry. The result cautions against
claiming a blanket win for statements. These exploratory cases were
chosen after seeing author work; don't pool them with the primary study.

We also repaired **both** missing diagnostics. Six further independent
readers saw the [revised reports](results/improved.json). Capturing
executed links of comparison chains scored 24/24. Adding context *alongside*
the helper diff scored 21/24: one reader abstained on three values that
were present. Both designs now exposed all eight answers and got all
eight by majority. These are retests on known questions, not held-out
validation. Keep current `msg=` semantics unless intentionally changed.
[Raw answers](additional-readers.json) · [Scores](results/additional.json)

## Scope and safety

The [compiler](compiler.py.txt) replaces an assertion with a conditional
in the test module, preserving the original operator. It captures the two
operands of a single comparison once, clears temporary references in a
finally block, and calls the existing bounded equality explainer only on
failure. The [extension](chain.py.txt) carries forward the previous right
operand for chains up to eight links. Other expressions get source, not a
dump of locals. The [stress check](results/stress.json) retained -173 for
an awaited middle operand without executing the last bound, and localized
a custom-message byte mismatch. A compound predicate still had no useful
intermediate values. Helpers' `!=` semantics are not interchangeable with
statement `==`; the controls deliberately use distinct hooks.

The [statement checks](control.py.txt) exercise short-circuiting, calls,
awaits, lazy messages, walrus binding, hostile repr, non-bool comparisons,
comparison and truth exceptions, explicit raises, application assertions
and XFAIL. The [helper checks](helper_control.py.txt) cover relevant helper
semantics. Directly collected assertions survived -O under rewriting;
the plain and mixed control loaders refused optimized collection.
**A separate imported support.py with a failing bare assert went green
under -O** outside the rewrite scope, with both the chain and context
prototypes. A separate collection guard rejected both local and worker
runs before test imports. Require fail-closed behavior before adoption.

These prototypes are not safe drop-in loaders. Test modules imported
transitively before collection can miss instrumentation. Generated names
can be visible to introspection; holding operands may change destruction
timing. Custom messages, source caching and location fidelity, traceback
retention, previously imported modules, typing declarations, debugger
behavior, startup cost, unsupported loaders and cross-platform behavior
need further work. No attempt was made to prove full semantic equivalence,
measure human speed or justify rewriting arbitrary dependency code.

## Reproduction

Linux, CPython 3.15, locked dev environment, ty 1.4.0, Ruff 0.17.7.
Models: openai/gpt-6.2-sol, openai/gpt-6-luna and openai/gpt-6.1-terra at
medium thinking. [Author brief](author.md), [shared guide](base.md),
[reader brief](reader.md) and arm guides live here. Replaying does not call
models. Driver and consumer templates use .txt to keep intentionally
incompatible interfaces, invalid typing probes and bare assertions outside
the production test and typing trees. Run from repository root; the
drivers stage package copies in temporary directories, not a sandbox.
Review archived Python before executing it.

```bash
lab=$(mktemp -d)
study=benchmarks/interface_design/assertions
for name in stage run controls supplement; do
    cp "$study/$name.py.txt" "$lab/$name.py"
done
export PYTHONPATH=$PWD
.venv/bin/python -B "$lab/run.py" "$lab/results"
.venv/bin/python -B "$lab/controls.py" "$lab/results"
.venv/bin/python -B "$lab/supplement.py" "$lab/results"
diff -rq "$study/results" "$lab/results"
```

See [stage](stage.py.txt) for exact assignment, temporary package edits
and check budget; [run](run.py.txt) for replay, typing and report generation;
[controls](controls.py.txt) and [supplement](supplement.py.txt) for semantic
checks and secondary results. The chain template is appended to the
compiler module, not imported on its own.

For new author workspaces, run `.venv/bin/python -B "$lab/stage.py" "$lab/work"`
with the same classic checkout and `PYTHONPATH`. The staged skill is specific
to the assigned assertion interface. Use `--historical` to omit the skill
and reproduce the original author guidance; see the
[staging protocol](../README.md#run-new-authors).

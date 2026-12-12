# Hybrid follow-up: do green suites actually check behavior?

[Hybrid](../frameworks/hybrid.py.txt) is a working experimental interface.
It reuses the Direct fixture and case adapters, plus Plan's data axes, with
assertions from the same import. There is no context parameter. Call fixtures
inside the body, use `@cases` with `.case(...)` for related values, and
`@using(each(...)).and_(each(...)).test` for independent choices. See the
[author guide](../prompts/hybrid.md), real [matrix](attempts/auth/hybrid/sol.py.txt),
[fixture](attempts/pool/hybrid/sol.py.txt) and [row](attempts/repo/hybrid/terra.py.txt)
submissions. Not a new production interface.

## What we ran

Nine fresh authors, same tasks, author prompt, models, effort and revision budget
as the [pilot](../pilot/README.md). Hybrid had a single import and explicit guidance
on which syntax to use for each task. The author-side check runs ty and tests,
not Ruff. CPython 3.15.0, Ruff 0.17.7 and ty 1.4.0. Replaying all 45 original
submissions with the updated tools reproduced the pilot results exactly;
their historical first checks were not rerun. Three independent fresh reviewers
saw anonymized Hybrid, Classic and Plan suites in shuffled order without
execution results. [Reviews](reviews), [originals and history](attempts),
[standard results](results.json), [behavioral evidence](evidence.json).

Hybrid: 6/9 first checks passed, 8/9 final suites passed strict ty, both
reference runs, lifecycle/input audit and a sample selector rerun. Sol and
Terra passed each first check. Luna recovered from multiline decorator syntax
and using a loaded value as a context manager, but its pool suite went from
expecting fixture injection to an incomplete try block. Keep that miss in the
denominator. All six parameterized suites rejected both incompatible signature
changes. Across 48 primary mutation runs, 45 produced JUnit failures and three
produced errors. **That is not 48 demonstrated behavioral assertions.**

## Stronger check

The new behavioral experiment is separate from the primary pilot mutations.
A witness program distinguishes each faulty subject from the original. Each
mutation records whether its relevant path ran. For credit, at least one original
selector must produce an assertion failure, pass alone on the reference,
then reach the changed path and fail by assertion alone in a fresh process.
The harness checks JUnit assertion diagnostics, not arbitrary nonzero exits.
An explicit assertion can still test a side effect rather than the intended
property. Failures masked by cleanup exceptions can be undercounted.
Source review is complementary, not part of the numeric score.

The two [calibration controls](../scenarios/auth/control.py.txt) exercise exactly
the same 36 inputs, type-check and pass on the reference. Replacing the
expectation with the result itself gives **0/36** assertion failures when all
decisions are inverted, versus **36/36** for the policy table. All 18 submitted
authorization suites rejected all 36 inverted decisions (648 observed failures).
Inversion counts as a single fault per suite, with one selector confirmed in
isolation. It does not check every possible decision bug or return type.

| Scenario | Green and audited | Isolated assertion / probes | Suites catching every probe |
|---|---:|---:|---:|
| Authorization | 18/18 | 18/18 | 18/18 |
| SQLite store | 17/18 | 74/85 | 8/17 |
| Async pool | 15/18 | 35/60 | 1/15 |
| Total | 50/54 | 127/163 | 27/50 |

| Interface | Green and audited | Isolated assertion / probes | Suites catching every probe |
|---|---:|---:|---:|
| pytest | 9/9 | 23/30 | 5/9 |
| Classic | 9/9 | 23/30 | 4/9 |
| Context | 8/9 | 20/26 | 5/8 |
| Direct | 7/9 | 18/22 | 4/7 |
| Plan | 9/9 | 23/30 | 5/9 |
| Hybrid | 8/9 | 20/26 | 4/8 |

Only audited suites get probes. Task mix differs, so these fractions do not
establish an interface ranking. Of the other 36 probes, six reached the changed
path and stayed green, nine never exercised the distinguishing condition, eight
failed without a recognized assertion, seven had full-suite assertion failures
that did not reproduce in isolation, and six timed out. A logged hit shows
execution of the injected change, not necessarily a change in observed output.

### Example: an extra permit after a rejected release

The [Hybrid/Terra suite](attempts/pool/hybrid/terra.py.txt) checked both the
ValueError message and that closing the pool still reported an outstanding lease.
Neither proves another borrower cannot enter. The faulty pool records a new
permit *and* raises the correct exception. The [independent review](reviews/pool.md)
also identified this weakness (suite H).

In a scratch copy, replacing the close check in the foreign-release test
with the following check kept ty, the reference and the audit green and
changed `spare_on_foreign` from survived to an isolated assertion failure.
The submitted file and recorded score remain unchanged.

```python
resource.waiting.clear()
borrower = asyncio.create_task(resource.acquire())
try:
    await asyncio.wait_for(resource.waiting.wait(), 1)
    assert_false(borrower.done())
finally:
    borrower.cancel()
    await asyncio.gather(borrower, return_exceptions=True)
```

The [Classic/Sol pool suite](../pilot/attempts/pool/classic/sol.py.txt) was
the only one to catch all four pool changes with independent assertions.
The [pool reviewer](reviews/pool.md) also preferred it. The [SQLite](reviews/repo.md)
and [authorization](reviews/auth.md) reviewers preferred Plan examples.
The evidence favors teaching observable state transitions, not adding
more syntax. Next experiment: randomize a short example of probing the
postcondition after a rejected action while holding the interface fixed.

## Replay

Follow the [pilot setup](../README.md) to create the extras directory.
From the repository root:

```sh
uv run --locked python -m benchmarks.interface_design.evaluate --hybrid \
  "$bench/hybrid/attempts" "$lab/extras" --output "$lab/hybrid.json"
uv run --locked python -m benchmarks.interface_design.summarize "$lab/hybrid.json"
uv run --locked python -m benchmarks.interface_design.evidence \
  "$lab/extras" "$lab/evidence.json"
```

The last command checks the controls and both archives. Use `--hybrid` on
both prepare and evaluate when dispatching a fresh set of nine jobs.
The original review key and all model submissions are retained; generating
new submissions is stochastic. Timeouts and scheduling-sensitive outcomes
may vary.

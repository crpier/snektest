# Pilot findings

**Try typed case registration and source composition independently.** Plan
was easiest to get green on the first attempt here; Direct was most often
among the maintenance reviewers' favorites. These measure different things.
Do not replace Classic based on one trial per cell.

## Design

45 fresh author sessions: three scenarios × five interfaces × GPT-6.2 Sol,
GPT-6 Luna and GPT-6.1 Terra, medium thinking. Two other Sol sessions
implemented the prototypes. Each author received one task in a dedicated
temporary directory, the implementation to test and a short interface guide,
with one optional revision after feedback. 59 source-bearing checks;
one empty check directory had no submitted source and was excluded.
Six fresh GPT-6.3 Astra reviews, two per scenario, randomized order and
withheld keys. They saw neither scores nor model identities. See
[protocol and replay](../README.md).

Baseline fddd5c20feee13cc4af8304ecdc95a0ab05878a2, Linux CPython 3.15.0,
Snektest 0.17.0.dev0, ty 1.1.0, pytest 9.2.0, pytest-asyncio 1.5.0.
Exact submissions and first attempts are under [attempts](attempts).
The final replay reproduced [results.json](results.json) byte-for-byte.

## Results

| Group | N | First | Clean | Audit + sample | Failure | Error | Bytes | Required | Median lines |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| classic | 9 | 6 | 9 | 9 | 50/54 | 2 | 6/6 | 6/6 | 74 |
| pytest | 9 | 7 | 9 | 9 | 52/54 | 0 | 0/6 | 0/6 | 72 |
| context | 9 | 7 | 8 | 8 | 45/48 | 3 | 6/6 | 6/6 | 73 |
| direct | 9 | 5 | 7 | 7 | 40/42 | 1 | 5/5 | 5/5 | 70 |
| plan | 9 | 9 | 9 | 9 | 48/54 | 3 | 6/6 | 6/6 | 79 |
| sol | 15 | 13 | 15 | 15 | 84/90 | 6 | 8/10 | 8/10 | 80 |
| luna | 15 | 6 | 12 | 12 | 65/72 | 2 | 7/9 | 7/9 | 72 |
| terra | 15 | 15 | 15 | 15 | 86/90 | 1 | 8/10 | 8/10 | 72 |
| auth | 15 | 13 | 15 | 15 | 90/90 | 0 | 12/15 | 12/15 | 37 |
| pool | 15 | 9 | 13 | 13 | 62/78 | 8 | 0/0 | 0/0 | 93 |
| repo | 15 | 12 | 14 | 14 | 83/84 | 1 | 11/14 | 11/14 | 74 |
| Overall | 45 | 34 | 42 | 42 | 235/252 | 9 | 23/29 | 23/29 | 73 |

First and Clean count suites. Failure is JUnit failures / executed primary
mutants; Error counts additional JUnit errors. Bytes and Required are rejected
signature changes / eligible controls. 0/0 means not applicable. Median lines
includes blanks and comments. Mutation denominators exclude suites that
did not pass the reference; do not rank small unequal samples by percentage.

- All 15 authorization suites ultimately passed 36 distinct cases and
  flagged all six primary faults. [Direct/Sol](attempts/auth/direct/sol.py.txt)
  shows the benefit of typed, named registration without tuple unpacking.
  The [maintenance reviewer](reviews/auth-maintenance.md) picked both
  Direct/Sol and Direct/Terra, and noted unused Context arguments.
- The [pool review](reviews/pool-quality.md) independently spotted both
  double releases in [Context/Luna](attempts/pool/context/luna.py.txt)
  and [Direct/Luna](attempts/pool/direct/luna.py.txt). The scope annotation
  cannot establish who owns an early release. [Plan/Luna](attempts/pool/plan/luna.py.txt)
  was green even when cancellation returned a connection: its handler
  accepted both normal completion and cancellation. The reviewer spotted
  this too. [Maintenance picks](reviews/pool-maintenance.md): Direct/Sol
  and Classic/Sol. Both use explicit, reusable ownership patterns.
- [Direct/Luna on SQLite](attempts/repo/direct/luna.py.txt) first imported
  prototype names from stock Snektest, then switched to stock parameterization
  but retained bare @test. That is a failed attempt under this packaging,
  not proof the Direct syntax is hard. [Maintenance picks](reviews/repo-maintenance.md):
  Direct/Terra and pytest/Terra. [Quality review](reviews/repo-quality.md)
  suggested testing deletion by position. In two **post hoc** mutations,
  six of 14 runnable suites missed either always deleting the first or
  always deleting the last row (22 of 28 runs caught the defect).
- Across primary mutations there were 235 failures, 9 errors, 7 process
  timeouts (all pool), and one green survivor. Failed reference suites,
  timeouts and collection failures receive no credit. The pool trace counts
  only successful closes: a first instrumentation pass also counted rejected
  close attempts; correcting that changed only pytest/Terra's pool audit.
- Stock ty caught both registration changes in all 23 eligible Snektest
  suites (including Classic) and neither in the six pytest suites. These
  are narrow tests of registration, not general typing support. In a separate
  controlled third-input probe Classic accepted an incompatible bytes annotation;
  Plan and Direct rejected it. Context also rejected passing Session where Case
  was required. See [static probes](../probes).

## Limits and next decision

One sample per cell; model and reviewer preferences, documentation, and prior
familiarity can dominate. Separate working directories and prompts are not
a sandbox: agents shared the project environment and may inherit its stock
Snektest instructions. Prototype imports and assertion imports differed,
and pytest had an async plugin preconfigured. No token, cost, documentation
lookup or agent wall-clock telemetry was measured. Results say nothing yet
about unguided discovery, maintenance edits, Hypothesis or typing-contract
authoring. No production changes or broad release-readiness claim.

For a second round, expose each prototype through one consistent import,
hold fixture syntax constant while varying case registration, then reverse.
Use fresh tasks, repetitions, and a maintenance change (adding a third axis
or changing the fixture's owner). Include the stricter deletion checks in
the next fixed benchmark, not retroactively in this pilot.

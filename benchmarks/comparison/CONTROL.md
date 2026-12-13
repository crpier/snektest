# Comparison controls

Run from the checkout root on Linux with CPython 3.15:

```sh
uv run --locked --with pytest==9.2.0 --with pytest-asyncio==1.5.0 \
  python -m benchmarks.comparison.check
```

This command needs no existing study directory or agent launcher. It uses
only repository fixtures, including archived submissions for the frozen
staging control; it does not execute those submissions.
It runs trusted benchmark code with the current checkout and the `uv` interpreter,
uses `ty` on `PATH` for the scoring smoke test, and removes its temporary
workspaces on exit. A discrepancy exits nonzero and identifies the failed
control. This is a replay check, not a sandbox.

- **Independent witnesses:** Seven historical witness programs from
  [`interface_design/scenarios`](../interface_design/scenarios/) accept their
  clean references with no hits and reject all **26** reached mutants (24
  primary faults and two Repo recovery faults) by assertion. The independent
  process executes each program unchanged, directly calling the selected test
  for the three decorated witnesses. It checks exception types, including
  pure assertion groups, rather than matching traceback text or asking the
  scorer whether its own classification was correct.
- **Runner calibration:** Real pytest and Snektest collection and isolated
  selectors exercise exceptions, `raises` type/regex/missing mismatches, pure
  and mixed groups, fixture setup and teardown, skip/xfail, and timeouts. The
  Snektest controls also cover leaked tasks. The probe checks distinguish a
  meaningful rejection from a reached but vacuous test, absent hit markers,
  application exceptions (including an application assertion), a wall timeout,
  and a failure that depends on previous tests running in the same suite.
- **Score CLI smoke:** Two explicit batches score synthetic 36-row Auth tests
  for both frameworks and a runtime-valid but untyped, vacuous submission. The
  latter remains scored with zero detections and independently fails the type
  check and lifecycle audit. Earlier scores are preserved, an unrequested job
  is ignored, and the synthetic `work/` files remain byte-for-byte unchanged.
- **Guidance CLI:** Stage all five fresh modes, including the default, and check
  the skills and their pointers in both arms. Invoke the offline Snektest docs
  and examples shim and check that it rejects unsupported arguments. Reports
  distinguish unavailable observations from mapped request counts; a synthetic
  session checks duplicate handling and the absence of raw session data in
  outputs. Extra or edited staged inputs are rejected rather than scored or
  reported. Frozen flags reject guidance overrides; on redesign, first and
  final replays retain the archived input and attempt data without fresh
  provenance. Classic uses its full guide without topics and refuses replay.
  These controls do not establish that an author read, activated or benefited
  from the staged guidance.

On the pre-redesign checkout, the synthetic Snektest controls use `@test()`
with helpers, `Param`, and `load_fixture`; pure groups are then incidental in
Snektest's scorer calibration because the runner reports them as errors. On a
checkout with `@cases`, the controls use native assertions, registered cases,
managed fixture calls, and expect pure assertion groups to be classified as
assertions. These are compatibility controls, not translations of the frozen
consumer submissions. Replay those unchanged on their matching interface.

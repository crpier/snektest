# Routing author submissions

These four fresh jobs used Snektest for the same two scenarios. The stock and
alternate conditions routed authors to guidance differently; they did not use
different graders. `submissions/*.py.txt` preserves the verified final bytes
(matching the last recorded public check). The two `*-first.patch` files apply
to the corresponding finals and recover the exact first checked drafts. Both
Lanes first drafts passed their public check and were subsequently revised.

| Job | Scenario | Routing | First draft (cases; witnesses) | Submitted final (cases; witnesses) |
| --- | --- | --- | --- | --- |
| 09 | Stockroom | Stock | — | 14; 5/5 |
| 10 | Stockroom | Alternate | — | 12; 5/5 |
| 11 | Lanes | Alternate | 5; 4/5 | 6; 4/5 |
| 12 | Lanes | Stock | 5; 5/5 | 6; 5/5 |

Both Lanes revisions added a passing case but did not change their witness
counts. All the suites in the table passed independent strict `ty` and two
clean reference runs. These are four submissions, not an estimate of a routing
effect.

## Post-hoc witness (not author credit)

In job 11, the `early` fault in the [Lanes oracle](../../../interface_design/scenarios/lanes/oracles.json)
lets the 4-unit contender reserve when only 1 unit is free. The 1-unit contender
rechecks but cannot get a ticket. In both of the author's versions,
`test_release_wakes_all_and_contenders_that_do_not_fit_wait_again` reaches the
fault, then line 122 (`small_ticket = await small.ticket()`) raises an ordinary
`TimeoutError` from the 2-second `asyncio.wait_for` in `Contender.ticket` (line
21). The stock scorer records `reported_timeout`, not an assertion witness.

A separate replay of the [final suite](submissions/job11.py.txt) moves only the
existing `assert not large.task.done() and not medium.task.done()` immediately
before that await, after all three recheck callbacks. The same isolated selector
passes on the reference and now fails at line 122 on the mutant with a recorded
fault hit: the first clause, `not large.task.done()`, is false. This replay
scores 5/5; the submitted job 11 remains 4/5.

## No-model replay

From the checkout root on Linux, with uv, CPython 3.15.0, `patch`, and a cache
already populated with the locked dependencies and pinned scorer extras:

```bash
bash benchmarks/diagnosis_repair/routing/authors/replay.sh [external-parent]
```

Omit `external-parent` to use `${TMPDIR:-/tmp}`. The offline replay creates a
fresh external run directory with a private environment and cache home. It
recreates the scorer inputs from the archived sources, stock config, and
checkout scenarios; it neither restages guidance nor reruns public checks. It
checks source/config/scenario digests, the clean and strict-typing results,
witness counts, and the difference between a reached timeout and an isolated
assertion. Full scorer JSON stays in the external run directory.

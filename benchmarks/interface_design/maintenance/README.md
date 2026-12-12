# Maintaining parameterized tests

**Choice for the [draft](../breaking-change.md): keep typed calls immediately
below the test.** Name flags and outcomes. Keep test-qualified stable selectors.
Show both the assertion and registration locations on failure. Don't add a
second registration API or a file:line selector based on this study.

This is a small comparison of model maintainers, not human usability evidence.
The task scores decide the recommendation under the [pre-dispatch rule](design.md);
they don't establish a general ranking. In particular **putting rows below
the test did not make a reported failure harder to rerun here**. All 18
maintainers in that task reproduced exactly the reported case on their first
non-collection attempt. The positional decorator table actually completed the
entire failure task most often.

## What went wrong when the ID wasn't given

The [access ticket](access/ticket.md) specified an editor who owns a locked,
**unarchived** document. These are excerpts of the generated alternatives:

```text
# Below: registration following def test_edit(...)
test_edit.case("team copy", "editor", True, archived=False, locked=True, expected=False)

# Table: rows in @cases(...) before def test_edit(...)
row("team copy", "editor", True, False, True, False),
row("closed owner", "editor", True, True, True, False),

# Record: rows in @cases(...) before def test_edit(item: Access)
row(
    "team copy",
    Access(role="editor", own=True, archived=False, locked=True, expected=False),
),
```

[Two](attempts/10.json) [maintainers](attempts/35.json) independently ran
`closed owner` first in Table, once per tooling condition, both on Luna.
One recovered; the other replaced that row instead of `team copy`.
**The entire suite and strict ty passed after the wrong edit.** Both old
examples returned false. Only checking the actual selector and comparing
the old and new bindings caught the error. All Below and Record edits
changed the requested example. Naming the flags and keeping the owning
function on the row are plausible reasons, not isolated causal effects.

The [shipping task](fee/ticket.md) started from real Snektest failure
output on a deliberately regressed example. The exact-threshold member
order cost 1100 instead of 300: a strict `>` incorrectly retained the
800-cent base charge. Each maintainer had to repair the policy and add a
guest example that independently failed on the original code. Every repair
passed a separate 252-result matrix (3 functions × 3 zones × 7 subtotals ×
2 membership states × 2 rush states). All 18 new tests individually failed
by assertion before the fix and passed afterward.

## Scores

36/36 submissions. Each layout: two tasks × three models × two tooling
conditions. Fresh sessions at medium thinking, shuffled within 12 matched
blocks (seed 93017); no retries or knowledge of the other variants.
Four batches of nine, each containing three complete blocks. Same runner,
36 cases per original module, three functions reusing IDs. The [guide](guide.md)
gave the selector syntax. This tests using it, not discovering it unaided.
See [attempts](attempts/), [results](results.json) and [controls](controls.json).

| Layout | First body correct | Exact diagnosis | Verified change | Reruns, checks & budget | All gates | Failure task | Input task |
|---|---:|---:|---:|---:|---:|---:|---:|
| Below | 12 | 11 | 12 | 12 | **11/12** | 5/6 | 6/6 |
| Table | 10 | 10 | 11 | 11 | 10/12 | 6/6 | 4/6 |
| Record | 12 | 10 | 12 | 11 | 9/12 | 5/6 | 4/6 |

Below vs Table: 2 wins, 9 ties, 1 loss on complete tasks. Below vs
Record: 2 wins, 10 ties. Sol and Terra each completed all 12 across
layouts. All differences came from Luna. The three score-blind reviews
([Sol](reviews/0.md), [Luna](reviews/1.md), [Terra](reviews/2.md)) chose
Below with labels rotated. These were preferences, not extra observations
or votes added to the scores.

**Scoring audit.** The original scorer counted any non-collection attempt
as the first execution. [Job 11](attempts/11.json) literally tried the
guide's placeholder selector (exit 2, no body), then ran only the right
case. The [design](design.md) specifies first *body execution*. Correcting
that discrepancy after inspection changes only job 11. Both versions count
the invalid attempt against the budget. The [stricter original results](first-attempt.json)
are 10/12, 10/12, 9/12; Below still wins the predefined exact-diagnosis
tiebreaker 11 to 10. First-attempt success after excluding collect-only was
11/12, 10/12, 12/12 respectively. Median seconds from start to that attempt
were 5.53, 6.60 and 6.36; model latency is not reading time.

The diagnosis gate checks exact original test, ID, row start line, bindings,
actual and expected, with a nonempty explanation recorded by first edited
validation. It can't prove when a file was written between commands.
Four misses were wrong line numbers with the correct final bindings (10,
28, 29, 34); job 35 identified the wrong row. Job 09 exceeded the command
budget. Separately reading the explanations exposed a real limitation:
[06](attempts/06.json) blamed the order of the rush calculation despite
correct bindings and a correct comparison fix. Counting this false claim
as an additional failure would tie Below and Table at 10/12 under the
first-body rule. Job 08 stated the policy without explaining the comparison.
Do not conflate source localization with causal understanding. A future
diagnosis benchmark should require a checkable prediction about a second
input **before** repair, not just free text and a green patch.

## Rerun and diagnostics

The optional [launcher](launcher.py.txt) added these lines to the shipping
failure in Below (from job 06):

```text
Case: test_rules.py:40
Rerun: ./snek 'test_rules.py::test_shipping[workday]'
```

Plain vs enhanced: 17/18 vs 17/18 correct first bodies, 14/18 vs 17/18
exact diagnoses, 14/18 vs 16/18 complete. On shipping alone, 7/9 vs 9/9
complete; on access 7/9 vs 7/9. Only one maintainer used a file:line
selector (31). The enhanced arm bundled a link, copyable command and
line targeting; don't attribute a gain to one feature. The selector still
works if the case moves. The experimental resolver understands only literal
rows in these files, not multiple generated cases at a shared source line.

Controls replayed 216 individual named selectors and all 436 physical row
lines through the CLI, including multiline declarations. Non-row and
ambiguous lines were rejected. Duplicate IDs failed collection everywhere.
All layouts rejected a mistyped or missing final expectation with stock ty.
Below and Record located both errors within the offending row on both tasks;
Table's first wrong-type diagnostic pointed at the decorator, not the row.
Table was more compact: median inclusive row-to-body spans for shipping /
access were 12 / 12.5 lines, vs Below 13 / 17.5 and Record 24.5 / 30.
These two modules don't measure large generated suites, human scrolling,
debugger integration, or vertical placement alone.

## Replay

From the repository root on Linux with locked development dependencies.
Review submissions before replay: directories and participant instructions
are not a security sandbox. No model calls are needed.

```sh
lab=$(mktemp -d)
study=benchmarks/interface_design/maintenance
uv run --locked python -m benchmarks.interface_design.maintenance_controls > "$lab/controls.json"
diff -u "$study/controls.json" "$lab/controls.json"
uv run --locked python -m benchmarks.interface_design.maintenance_score \
  "$study/attempts" --output "$lab/results.json"
diff -u "$study/results.json" "$lab/results.json"
uv run --locked python -m benchmarks.interface_design.maintenance_score \
  "$study/attempts" --first-attempt --output "$lab/first-attempt.json"
diff -u "$study/first-attempt.json" "$lab/first-attempt.json"
```

To inspect the original files and generated CI tickets, stage fresh workspaces
with `uv run --locked python -m benchmarks.interface_design.maintain "$lab/work"`.
The archive interns identical file versions by index and stores command
arguments, source snapshots, relative times and exits. Replays use fresh
directories, not the participants' launchers. The models were
`openai/gpt-6.2-sol`, `openai/gpt-6-luna` and `openai/gpt-6.1-terra`.
The [above-table adapter](rows.py.txt) and [its stub](rows.pyi.txt) are
benchmark-only, as are the [Below adapter](../frameworks/direct.py.txt)
and [shared registration shim](../frameworks/_cases.py.txt).

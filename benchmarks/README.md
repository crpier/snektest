# Benchmarking changes to Snektest

Choose the question first:

- **Can an editor run the right case and navigate its failure?** Try the standalone [Neovim prototype](editor_loop/README.md) in a disposable project, including its headless interactive debugger check.
- **How long until the first test or failure?** The [developer loop](developer_loop/README.md) measures fresh processes, exact selection, real failure history and peak memory, with a matched debugger-import experiment.

- **What can pass despite an actual failure?** Replay the [green-run audit](green_runs/README.md) with its paired healthy and failing controls. It distinguishes runner gaps, reporting semantics and weak expectations.
- **What carries over between cases?** Run the [isolation matrix](isolation/README.md) to distinguish leak detection, cleanup, process isolation and order-dependent false passes.
- **Can a suite catch lost work and incorrect effects across processes?** Replay the [settlement benchmark](settlement/README.md) with a frozen application, two suites and nine individual defects.
- **What happens when the application changes or a run fails?** Follow the [testing evolution studies](testing_evolution/README.md) for suite maintenance, fixture lifetimes, cross-process evidence and diagnosis in Neovim.
- **Does controlled delivery expose ordering bugs that real workers miss?** Read the [Flask/Celery investigation](controlled-delivery.md) and run its [isolated Redis reproduction](controlled_delivery/README.md).
- **Can maintainers diagnose and repair a failing application?** The [diagnosis and repair pilot](diagnosis_repair/README.md) separates CI-only observations from root causes and checks each repair against both public suites and hidden controls.
- **What changed when authors extended existing tests or wrote async tests from scratch?** See the [paired product-guidance pilot](paired_pilot/README.md) for all eight submissions, isolated detections, costs and a no-model replay.
- **Does this checkout still run the same AI-written suites and detect the same defects?** Replay the frozen submissions. No model or credentials needed. The submissions use the redesigned API.
- **Can agents write better tests with this checkout?** Stage fresh assignments. This works with both the classic API and the redesign. It requires new authors; replaying old source cannot measure authoring difficulty or cost.
- **Is the runner faster or using less memory?** Use the [CLI performance and typing lab](comparison/PERFORMANCE.md) on the redesign, or the [large-suite memory benchmark](../docs/large-suite-memory.md). Neither measures how well agents write tests.
- **How were the interfaces chosen?** The [historical studies](interface_design/README.md) include their own frozen attempts, controls, reviews and replay instructions. Their adapters target the older API.

## What counts as a candidate?

For new agent authoring and maintenance comparisons, evaluate the **recommended
experience** by default: API, types, diagnostics, project instructions, a
version-matched skill where available, focused docs and runnable examples. This
also applies to [new interface prototypes](interface_design/README.md#run-new-authors).
Give each prototype its own triggers, decisions, failure-repair workflow and
examples. Spend comparable design effort rather than imposing identical wording
or document lengths. Keep details behind task-specific pointers.

- **Product** (default): compare what each framework supplies. Snektest ships a
  skill; the pinned pytest pair doesn't. Both get a short project pointer.
- **Matched**: give both arms tailored skills to compare APIs under similar
  guidance. The pytest skill is benchmark-authored, not an upstream artifact.
- **Plain**: measure out-of-the-box use with discoverable docs but no skill or
  pointer. For targeted ablations, use `skill-only` or `docs-only` with the
  [documented placement per arm](comparison/STAGING.md#choose-the-guidance-condition).

Before a held-out study, develop guidance on separate tasks and freeze it with
its candidate. Don't teach the benchmark's faults or solutions. Record the
revision, model, tools, skill discovery settings and guidance fingerprints.
Archive the exact materials privately; don't publish run paths or transcripts.
Keep non-activation and failed attempts in the results. A staged skill, a tool
request, a successful read and a better behavioral test are different evidence.
Include guidance in time, tokens and cost. Assess reference validity, isolated
fault detection, typing, attempts and, for maintenance, whether edits preserve
existing expectations. Report guidance conditions separately. Framework-only
performance and correctness checks don't require skills.

## Quick start

Use Linux, GIL-enabled CPython 3.15 and the repository's pinned `uv` version. From the project root in Bash:

```bash
uv sync --locked --group dev
lab=$(mktemp -d)
compare() {
    local module=$1
    shift
    uv run --locked --with pytest==9.2.0 --with pytest-asyncio==1.5.0 \
        python -m "benchmarks.comparison.$module" "$@"
}
compare check
```

[Check](comparison/CONTROL.md) exercises the installed runners against known outcomes and verifies independent witnesses for all 26 defects. It works on both APIs. The pytest plugin is pinned because assertion classification uses pytest internals. No benchmark dependencies are added to the shipped package.

**Review code before executing it.** These labs run Python with the caller's permissions. Separate directories, instructions and subprocess timeouts are not a security sandbox. Use an isolated environment for untrusted authors or submissions. Keep raw logs and run directories outside the checkout.

### Replay after a framework change

Use a checkout containing `@cases`, native assertion rewriting and direct fixtures. The pre-redesign API cannot run these submissions unchanged; staging rejects it instead of adapting the tests. The benchmark itself does not install or switch framework versions.

```bash
compare stage "$lab/final" --frozen
compare score "$lab/final"
compare report "$lab/final"
compare report "$lab/final" --json > "$lab/final.json"
diff -u benchmarks/comparison/baseline/report.json "$lab/final.json"
```

A diff is evidence to inspect, not necessarily a regression. The report checks source and configuration identity, but it does not automatically rescore a new checkout. Stage a **new run** for each revision. Compare individual `scores/jobNN.json` files for exact selectors and failures; raw timestamps and paths will differ. To test the original first drafts, repeat in another directory with `--frozen --first`. The archived time, token and cost counters always describe the full original author sessions, not the time or cost to replay them.

### Run new authors

```bash
uv run --locked snektest --agent-docs
uv run --locked snektest --example basic
uv run --locked snektest --example parametrize
uv run --locked snektest --example fixtures
compare stage "$lab/fresh"                       # product
# Alternatives, each in a new directory:
compare stage "$lab/matched" --guidance matched
compare stage "$lab/plain" --guidance plain
```

1. Follow `jobs.json` in order. Start each independent session **in its own `work/jobNN` directory** with project instructions and skills enabled, excluding inherited and unrelated guidance. Send **only** that job's `prompt.txt`. Let the agent discover guidance; don't inject the skill or remind an agent that misses it. Do not let authors see other submissions, the hidden faults, scores, or this repository. Use equal context, model and effort settings. The original run used six concurrent authors per batch, with framework pairs scheduled together. The harness does not launch or pay for model sessions.
2. Each author writes `test_solution.py` and runs `./check` once, with one optional revision and recheck. Keep failed attempts and nonresponses. Do not coach authors or reroll a failed assignment. Review the finished submissions before replaying.
3. Optionally collect [per-job usage](comparison/REPORTING.md#optional-author-telemetry) from explicitly selected Pi sessions. No telemetry is required for behavioral scoring.
4. Run `compare score "$lab/fresh"` and `compare report "$lab/fresh"`. Scoring accepts explicit job IDs for finished batches. A missing submission is recorded and returns nonzero; an incomplete report is not a full comparison.

See [staging](comparison/STAGING.md), [scoring](comparison/SCORING.md) and [reporting](comparison/REPORTING.md) for flags, evidence and denominators.

## Original paired study

The [baseline](comparison/baseline/) predates skill-enabled staging and is not a `plain` control. It comes from 36 fresh GPT-6.2 Sol sessions at medium effort, three repetitions of six tasks per framework. The fixed schedule uses seed 493817. The development checkout used CPython 3.15.0, ty 1.4.0, pytest 9.2.0 and pytest-asyncio 1.5.0 with a shared event loop. The original harness supplied some project-level Snektest instructions to both arms. Agents were instructed to stay within their own workspaces; this was not OS-enforced. The scenarios were reused, not held out.

| Original observation | Snektest | pytest |
| --- | ---: | ---: |
| First checks passing both strict ty and execution | 17/18 | 18/18 |
| Final checks passing both | 18/18 | 18/18 |
| First-draft verified detections | 62/78 | 63/78 |
| Final verified detections, including SQLite recovery | 64/78 | 63/78 |
| Suites detecting every assigned defect | 10/18 | 8/18 |
| Total tokens, including cache reads | 2,091,024 | 1,960,522 |
| Estimated author cost (USD, not billed charges) | 1.373 | 1.172 |

A detection requires an assertion on a reached fault, reproduced by a single selector that passes independently on the reference. A timeout, cleanup error or incidental exception is not enough. Each task contributes its own defect count, not one point per test. The 78 opportunities are **26 defects repeated three times**, not independent samples. Snektest won three matched pairs, lost two and tied thirteen. Median paired author time was 1.3 seconds longer for Snektest, including tool and provider waits. Do not infer a general winner from this one model and task set.

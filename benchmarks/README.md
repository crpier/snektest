# Benchmarking changes to Snektest

Choose the question first:

- **Does this checkout still run the same AI-written suites and detect the same defects?** Replay the frozen submissions. No model or credentials needed. The submissions use the redesigned API.
- **Can agents write better tests with this checkout?** Stage fresh assignments. This works with both the classic API and the redesign. It requires new authors; replaying old source cannot measure authoring difficulty or cost.
- **Is the runner faster or using less memory?** Use the [CLI performance and typing lab](comparison/PERFORMANCE.md) on the redesign, or the [large-suite memory benchmark](../docs/large-suite-memory.md). Neither measures how well agents write tests.
- **How were the interfaces chosen?** The [historical studies](interface_design/README.md) include their own frozen attempts, controls, reviews and replay instructions. Their adapters target the older API.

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
compare stage "$lab/fresh"
```

1. Follow `jobs.json` in order. Send **only** each `work/jobNN/prompt.txt` to an independent session. Do not let authors see other submissions, the hidden faults, scores, or this repository. Use equal context, model and effort settings. The original run used six concurrent authors per batch, with framework pairs scheduled together. The harness does not launch or pay for model sessions.
2. Each author writes `test_solution.py` and runs `./check` once, with one optional revision and recheck. Keep failed attempts and nonresponses. Do not coach authors or reroll a failed assignment. Review the finished submissions before replaying.
3. Optionally collect [per-job usage](comparison/REPORTING.md#optional-author-telemetry) from explicitly selected Pi sessions. No telemetry is required for behavioral scoring.
4. Run `compare score "$lab/fresh"` and `compare report "$lab/fresh"`. Scoring accepts explicit job IDs for finished batches. A missing submission is recorded and returns nonzero; an incomplete report is not a full comparison.

See [staging](comparison/STAGING.md), [scoring](comparison/SCORING.md) and [reporting](comparison/REPORTING.md) for flags, evidence and denominators.

## Original paired study

The [baseline](comparison/baseline/) comes from 36 fresh GPT-6.2 Sol sessions at medium effort, three repetitions of six tasks per framework. The fixed schedule uses seed 493817. The development checkout used CPython 3.15.0, ty 1.4.0, pytest 9.2.0 and pytest-asyncio 1.5.0 with a shared event loop. The original harness supplied some project-level Snektest instructions to both arms. Agents were instructed to stay within their own workspaces; this was not OS-enforced. The scenarios were reused, not held out.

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

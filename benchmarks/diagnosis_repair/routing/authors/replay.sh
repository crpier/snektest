#!/usr/bin/env bash
set -euo pipefail

checkout=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../../.." && pwd -P)
bundle="$checkout/benchmarks/diagnosis_repair/routing/authors"
if [[ $# -gt 1 ]]; then
    echo 'Usage: bash replay.sh [external-parent]' >&2
    exit 2
fi
parent=$(cd -- "${1:-${TMPDIR:-/tmp}}" && pwd -P)
case "$parent/" in
    "$checkout/"*) echo 'Replay requires a parent directory outside the checkout' >&2; exit 2 ;;
esac
export UV_CACHE_DIR="${UV_CACHE_DIR:-$(uv cache dir)}"
replay=$(mktemp -d "$parent/snek-routing-authors.XXXXXXXX")
echo "Replay evidence: $replay"
mkdir "$replay/cache" "$replay/tmp"
export XDG_CACHE_HOME="$replay/cache" TMPDIR="$replay/tmp" UV_PROJECT_ENVIRONMENT="$replay/venv"
export PYTHONDONTWRITEBYTECODE=1
unset VIRTUAL_ENV UV_RUN_RECURSION_DEPTH PYTHONOPTIMIZE PYTHONPATH PYTHONHOME

cd "$checkout"
uv run --offline --locked --python "${UV_PYTHON:-3.15.0}" \
    --with pytest==9.2.0 --with pytest-asyncio==1.5.0 \
    python -B - "$bundle" "$replay" <<'PY'
import json
import subprocess
import sys
from pathlib import Path

from benchmarks.comparison.score import digest
from benchmarks.comparison.stage import CONFIG
from benchmarks.interface_design.subjects import variants


def check(ok, label):
    if not ok:
        raise SystemExit(f"Replay mismatch: {label}")


def load(path):
    return json.loads(path.read_bytes())


def check_isolation(fault, label):
    witness = fault["witness"]
    check(witness and fault["signal"] == "assertion"
          and fault["reason"] == "isolated_reached_assertion", label)
    replay = fault["isolations"][-1]
    check(replay["selector"] == witness, label)
    clean, mutant = replay["reference"], replay["mutant"]
    check(clean["selectors"] == mutant["selectors"] == [witness]
          and clean["status"] == "pass" and clean["hit_count"] == 0
          and mutant["status"] == "assertion" and mutant["hit_count"] > 0, label)


def check_early(fault, job, phase, label):
    if job == "job12":
        check(fault["witness"] == "test_solution.py::test_every_contender_rechecks_but_only_one_fits",
              label)
        return
    selector = "test_solution.py::test_release_wakes_all_and_contenders_that_do_not_fit_wait_again"
    if phase == "post-hoc":
        check(fault["witness"] == selector, label)
        observed = fault["isolations"][-1]["mutant"]
        exc_type, source = "AssertionFailure", pending
    else:
        check(fault["signal"] == "timeout" and fault["reason"] == "reported_timeout"
              and fault["witness"] is None and not fault["isolations"], label)
        observed = fault["full"]
        exc_type, source = "TimeoutError", ticket
    check(not observed["command"]["timed_out"] and observed["hit_count"] > 0, label)
    test, = (case for case in observed["report"]["tests"] if case["name"] == selector)
    exc = test["exception"]
    check(exc["type"] == exc_type and any(
        frame["function"] == selector.split("::")[1] and (frame["source"] or "").strip() == source
        for frame in exc["traceback"]
    ), label)
    if phase == "post-hoc":
        check(exc["message"].startswith("Failed clause: not large.task.done()\n"), label)


check(sys.version_info[:3] == (3, 15, 0), "expected Python 3.15.0")
bundle, replay = map(Path, sys.argv[1:])
expected = load(bundle / "expected.json")
config = CONFIG.encode()
check(digest(config) == expected["config_sha256"], "workspace config")
for task, checksum in expected["scenario_sha256"].items():
    subjects = {name: digest(source.encode()) for name, source in variants(task, "oracles").items()}
    check(digest(json.dumps(subjects, sort_keys=True).encode()) == checksum, f"{task} scenario")

ticket = "small_ticket = await small.ticket()"
pending = "assert not large.task.done() and not medium.task.done()"
before = f"    {ticket}\n    {pending}\n".encode()
after = f"    {pending}\n    {ticket}\n".encode()
for phase, jobs in expected["runs"].items():
    run = replay / phase
    plan = []
    for job, (task, checksum, _, _) in jobs.items():
        plan.append(dict(id=job, task=task, framework="snektest", rep=1))
        work = run / "work" / job
        work.mkdir(parents=True)
        target = work / "test_solution.py"
        target.write_bytes((bundle / "submissions" / f"{job}.py.txt").read_bytes())
        if phase.startswith("first-"):
            with (bundle / "submissions" / f"{job}-first.patch").open("rb") as patch:
                subprocess.run(["patch", "-s", "-f", "-F", "0", target.name],
                               stdin=patch, cwd=work, check=True)
        if phase == "post-hoc":
            source = target.read_bytes()
            check(source.count(before) == 1, "post-hoc assertion position")
            target.write_bytes(source.replace(before, after))
        check(digest(target.read_bytes()) == checksum, f"{phase}/{job} source")
        (work / "pyproject.toml").write_bytes(config)
    (run / "jobs.json").write_text(json.dumps(plan), encoding="utf-8")
    print(f"Scoring {phase}", flush=True)
    subprocess.run([sys.executable, "-B", "-m", "benchmarks.comparison.score",
                    run, "--workers", "2"], check=True)
    for job, (task, checksum, cases, count) in jobs.items():
        score = load(run / "scores" / f"{job}.json")
        label = f"{phase}/{job}"
        check(score["source_sha256"] == checksum and score["runtime_valid"]
              and score["reference"]["stable"] and score["strict_ty"]["status"] == "pass"
              and (score["case_count"], score["score"], score["possible_score"]) == (cases, count, 5),
              label)
        for name, fault in score["faults"]["oracles"].items():
            fault_label = f"{label}/{name}"
            check(fault["reached"], fault_label)
            if task == "lanes" and name == "early":
                check_early(fault, job, phase, fault_label)
                if job == "job11" and phase != "post-hoc":
                    continue
            check_isolation(fault, fault_label)

print("Replay matched all four finals, both first drafts, and the post-hoc witness.")
PY

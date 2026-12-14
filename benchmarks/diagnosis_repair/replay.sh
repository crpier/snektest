#!/usr/bin/env bash
set -euo pipefail

checkout=$(pwd -P)
bundle="$checkout/benchmarks/diagnosis_repair"
if [[ $# -gt 1 || ! -f "$bundle/operator.py.txt" ]]; then
    echo 'From the Snektest checkout root: bash benchmarks/diagnosis_repair/replay.sh [external-parent]' >&2
    exit 2
fi
parent=$(cd -- "${1:-${TMPDIR:-/tmp}}" && pwd -P)
case "$parent/" in
    "$checkout/"*) echo 'Replay requires a parent directory outside the checkout' >&2; exit 2 ;;
esac

export UV_CACHE_DIR="${UV_CACHE_DIR:-$(uv cache dir)}"
replay=$(mktemp -d "$parent/snek-diagnosis.XXXXXXXX")
echo "Replay evidence: $replay"
mkdir "$replay/cache" "$replay/tmp"
export XDG_CACHE_HOME="$replay/cache" TMPDIR="$replay/tmp" PYTHONDONTWRITEBYTECODE=1
unset VIRTUAL_ENV UV_RUN_RECURSION_DEPTH PYTHONOPTIMIZE PYTHONPATH PYTHONHOME

uv run --offline --locked --no-sync --with pytest==9.2.0 --with pytest-asyncio==1.5.0 \
    python -B - "$bundle" "$replay" <<'PY'
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path


bundle, replay = map(Path, sys.argv[1:])
run = replay / "paired"
private = run / "private"


def load(path):
    return json.loads(path.read_bytes())


def compare(actual, expected, label):
    if actual != expected:
        raise SystemExit(f"Replay mismatch ({label}): expected {expected!r}, got {actual!r}")


def operate(command, work, *args):
    subprocess.run([sys.executable, "-B", bundle / "operator.py.txt", command, work, *args], check=True)


original = load(bundle / "results.json")
jobs = original["jobs"]
operate("preflight", replay / "preflight")
compare(load(replay / "preflight/preflight.json"), original["preflight"], "preflight")
operate("stage", run, "--seed", str(original["seed"]))
staged = load(private / "jobs.json")
compare(set(staged), set(jobs), "job names")
for job, expected in jobs.items():
    for key in ("arm", "subject", "selectors"):
        compare(staged[job][key], expected[key], f"{job} {key}")
    baseline = load(private / "baseline" / job / "baseline.json")
    compare(baseline["broken_case"], expected["broken_selector"], f"{job} broken selector")

# Keep the freshly staged CI and all other frozen inputs intact.
for job, expected in jobs.items():
    saved = bundle / "submissions" / job
    work = run / "work" / job
    for name, key in (("app.py.txt", "app_sha256"), ("CI.txt", "archived_ci_sha256")):
        compare(hashlib.sha256((saved / name).read_bytes()).hexdigest(), expected[key], f"{job} {name}")
    shutil.copyfile(saved / "app.py.txt", work / "app.py")
    for name in ("triage.txt", "diagnosis.txt"):
        shutil.copyfile(saved / name, work / name)
    with (replay / f"{job}-check.log").open("wb") as log:
        exit_code = subprocess.run(["./check"], cwd=work, stdout=log, stderr=subprocess.STDOUT).returncode
    check = load(private / "checks" / job / "1/check.json")
    compare(check["app_sha256"], expected["app_sha256"], f"{job} checked app")
    compare({
        "exit_code": exit_code,
        "types_exit_code": check["types"]["exit_code"],
        "public_exit_code": check["public"]["exit_code"],
    }, expected["first_check"], f"{job} first check")
    print(f"{job} first check: exit {exit_code}", flush=True)

for _ in range(original["grade_runs"]):
    before = set(private.glob("grade-*"))
    operate("grade", run)
    grade, = set(private.glob("grade-*")) - before
    compare(load(grade / "grade.json"), {
        "ok": True,
        "jobs": {job: expected["grade"]["ok"] for job, expected in jobs.items()},
    }, "grade summary")
    for job, expected in jobs.items():
        report = load(grade / job / "grade.json")
        compare(report["assigned_arm"], expected["arm"], f"{job} graded arm")
        compare(report["subject"], expected["subject"], f"{job} graded subject")
        compare(report["app_sha256"], expected["app_sha256"], f"{job} graded app")
        compare({
            "ok": report["ok"],
            "arms": {
                arm: {f"{phase}_exit_code": result[phase]["exit_code"]
                      for phase in ("collect", "public", "types")}
                for arm, result in report["arms"].items()
            },
            "hidden_exit_codes": [item["step"]["exit_code"] for item in report["hidden"]],
        }, expected["grade"], f"{job} grade")

print("Replay matched preflight, all six assignments and first checks, and both grades.")
PY

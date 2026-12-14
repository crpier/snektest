#!/usr/bin/env bash
set -euo pipefail

checkout=$(pwd -P)
bundle="$checkout/benchmarks/diagnosis_repair/followup"
if [[ $# -gt 1 || ! -f "$bundle/pilot.py.txt" ]]; then
    echo 'From the Snektest checkout root: bash benchmarks/diagnosis_repair/followup/replay.sh [external-parent]' >&2
    exit 2
fi
parent=$(cd -- "${1:-${TMPDIR:-/tmp}}" && pwd -P)
case "$parent/" in
    "$checkout/"*) echo 'Replay requires a parent directory outside the checkout' >&2; exit 2 ;;
esac

export UV_CACHE_DIR="${UV_CACHE_DIR:-$(uv cache dir)}"
replay=$(mktemp -d "$parent/archive-XXXXXXXX")
echo "Replay evidence: $replay"
mkdir "$replay/cache" "$replay/tmp"
export XDG_CACHE_HOME="$replay/cache" TMPDIR="$replay/tmp" PYTHONDONTWRITEBYTECODE=1
export COLUMNS=80 TERM=dumb NO_COLOR=1 PYTHON_COLORS=0
unset VIRTUAL_ENV UV_RUN_RECURSION_DEPTH PYTHONOPTIMIZE PYTHONPATH PYTHONHOME FORCE_COLOR

uv run --offline --locked --no-sync --with pytest==9.2.0 --with pytest-asyncio==1.5.0 \
    python -B - "$bundle" "$replay" <<'PY'
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path


bundle, replay = map(Path, sys.argv[1:])
src, run = replay / "source", replay / "run"
private = run / "private"


def load(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compare(actual, expected, label):
    if actual != expected:
        raise SystemExit(f"Replay mismatch ({label}): expected {expected!r}, got {actual!r}")


def codes(record, *phases):
    result = {}
    for phase in phases:
        step = record[phase]
        if step["timed_out"] or step["truncated"]:
            raise SystemExit(f"Replay {phase} timed out or exceeded the output limit; see {replay}")
        result[f"{phase}_exit_code"] = step["exit_code"]
    return result


def operate(command, work, *args):
    subprocess.run([sys.executable, "-B", src / "pilot.py", command, work, *args], check=True)


def stable_report(path):
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"\d+\.\d+s(?=\)$| ─+$)", "<duration>", text, flags=re.MULTILINE)
    # Python 3.15 patch releases can move the stdlib contextmanager frame.
    return re.sub(r'("<base-python>/[^"\n]*/contextlib\.py", line )\d+', r'\g<1><line>', text)


reference = load(bundle / "results.json")
exercises, jobs = reference["exercises"], reference["jobs"]
shutil.copytree(bundle / "assets", src / "assets")
for name in ("pilot.py", "excerpt.py", "pointer.txt"):
    shutil.copyfile(bundle / (name + ".txt" if name.endswith(".py") else name), src / name)
calibration = src / "calibration" / "check_excerpt.py"
calibration.parent.mkdir()
shutil.copyfile(bundle / "check_excerpt.py.txt", calibration)
subprocess.run([sys.executable, "-B", calibration], check=True)

preflight = replay / "preflight"
operate("preflight", preflight)
compare(load(preflight / "preflight.json"), reference["preflight"], "preflight")
for subject, exercise in exercises.items():
    for variant, expected in exercise["controls"].items():
        record = load(preflight / subject / variant / "preflight.json")
        label = f"preflight {subject}/{variant}"
        compare(record["selectors"], exercise["selectors"], label)
        compare(record["broken_case"], exercise["broken_selector"] if variant == "app" else None, label)
        compare(codes(record, "collect", "public", "types", "hidden"), expected, label)

operate("stage", run, "--seed", str(reference["seed"]))
stamp = load(private / "staged.json")
for key in ("seed", "versions", "provenance"):
    compare(stamp[key], reference[key], key)
staged = load(private / "jobs.json")
compare(set(staged), set(jobs), "job names")
for name, sha256 in reference["reports"].items():
    compare(digest(bundle / "reports" / f"{name}.txt"), sha256, f"archived report {name}")

for job, expected in jobs.items():
    plan, exercise = staged[job], exercises[expected["subject"]]
    for key in ("subject", "report", "pointer"):
        compare(plan[key], expected[key], f"{job} {key}")
    compare(plan["selectors"], exercise["selectors"], f"{job} selectors")
    baseline = load(private / "baseline" / plan["subject"] / "baseline.json")
    compare(baseline["broken_case"], exercise["broken_selector"], f"{job} broken selector")
    files = plan["tree"]["files"]
    guidance = reference["guidance_sha256"]
    compare(files["AGENTS.md"]["sha256"], guidance[plan["pointer"]], f"{job} pointer hash")
    compare(files[".agents/skills/snektest/SKILL.md"]["sha256"], guidance["skill"], f"{job} skill hash")
    work, saved = run / "work" / job, bundle / "submissions" / job
    archived = bundle / "reports" / f"{expected['archived_report']}.txt"
    compare(stable_report(work / "CI.txt"), stable_report(archived), f"{job} staged report")
    compare(set(plan["apps"]), set(expected["apps"]), f"{job} application modules")
    replacements = {
        f"{name}.txt": (name, sha256)
        for name, sha256 in expected["apps"].items() if files[name]["sha256"] != sha256
    } | {name: (name, sha256) for name, sha256 in expected["notes"].items()}
    compare({path.name for path in saved.iterdir()}, set(replacements), f"{job} archived files")
    for filename, (name, sha256) in replacements.items():
        compare(digest(saved / filename), sha256, f"{job} {filename}")
        shutil.copyfile(saved / filename, work / name)
    with (replay / f"{job}-check.log").open("wb") as log:
        exit_code = subprocess.run(["./check"], cwd=work, stdout=log, stderr=subprocess.STDOUT).returncode
    check = load(private / "checks" / job / "1/check.json")
    compare(check["checked"], True, f"{job} completed check")
    compare(check["apps"], expected["apps"], f"{job} checked modules")
    compare({name: note["sha256"] for name, note in check["notes"].items()}, expected["notes"], f"{job} notes")
    compare({"exit_code": exit_code, **codes(check, "types", "public")}, expected["first_check"], f"{job} first check")
    print(f"{job} first check: exit {exit_code}", flush=True)

operate("grade", run)
grade, = private.glob("grade-*")
compare(load(grade / "grade.json"), {
    "ok": True,
    "jobs": {job: expected["ok"] for job, expected in jobs.items()},
    "unexpected_work_entries": [],
}, "grade summary")
for job, expected in jobs.items():
    report = load(grade / job / "grade.json")
    for key in ("subject", "report", "pointer", "apps", "ok"):
        compare(report[key], expected[key], f"{job} graded {key}")
    for record in report["replays"]:
        compare(record["selectors"], exercises[expected["subject"]]["selectors"], f"{job} replay selectors")
    compare([
        {"ok": record["ok"], **codes(record, "collect", "public", "types", "hidden")}
        for record in report["replays"]
    ], expected["replays"], f"{job} replays")

print("Replay matched preflight, all eight assignments and first checks, and both grade replays per job.")
PY

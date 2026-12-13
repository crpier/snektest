"""Stage the fixed head-to-head author trial in a new directory."""

lazy import argparse
lazy import json
lazy import os
lazy import shlex
lazy import shutil
lazy import subprocess
lazy import sys
lazy from itertools import islice
lazy from pathlib import Path
lazy from typing import TypedDict

lazy from pydantic import TypeAdapter

lazy import snektest
lazy from benchmarks.comparison.guidance_manifest import freeze_guidance
lazy from benchmarks.comparison.stage_guidance import (
    MODES,
    GuidanceMode,
    guidance_files,
    write_guidance,
)

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[1]
BASELINE = ROOT / "baseline"
SCENARIOS = REPO / "benchmarks/interface_design/scenarios"
ASYNC = {"pool", "lanes", "updates"}
TEST = "test_solution.py"
COMMANDS = {
    "pytest": ("pytest", "-q", "-p", "pytest_asyncio.plugin", "-p", "no:cacheprovider"),
    "snektest": ("snektest",),
}
CONFIG = """[tool.ty.rules]
all = "error"
[tool.ty.analysis]
strict-equality-semantics = true
strict-generic-narrowing = true
[tool.pytest.ini_options]
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "session"
asyncio_default_test_loop_scope = "session"
"""
CLASSIC_PROMPT = (
    "Snektest assertion helpers for behavior checks and the guide's exception "
    "context manager where applicable"
)
REDESIGN_PROMPT = (
    "native Python assert for behavior checks, and the guide's exception context "
    "manager where applicable"
)


class Job(TypedDict):
    id: str
    task: str
    framework: str
    rep: int


class FreshJob(Job):
    guidance: GuidanceMode


def _workspace(
    folder: Path,
    job: Job,
    prompt: str,
    *,
    classic: bool,
    files: dict[str, bytes] | None = None,
) -> None:
    folder.mkdir()
    task = job["task"]
    framework = job["framework"]
    scenario = SCENARIOS / task
    for source, target in (("spec.md", "SPEC.md"), ("subject.py.txt", "subject.py")):
        shutil.copyfile(scenario / source, folder / target)
    if files is None:
        guide_name = "classic" if classic and framework == "snektest" else framework
        guides = ROOT / "guides"
        guide = (guides / f"{guide_name}.md").read_bytes()
        if task in ASYNC:
            guide += (guides / "async.md").read_bytes()
        (folder / "GUIDE.md").write_bytes(guide)
        if guide_name == "classic":
            prompt = prompt.replace(REDESIGN_PROMPT, CLASSIC_PROMPT)
    else:
        write_guidance(folder, files)
    framework_name = "Snektest" if framework == "snektest" else "pytest"
    assertions = (
        "Snektest assertion helpers"
        if classic and framework == "snektest"
        else "native Python assert"
    )
    (folder / "prompt.txt").write_text(
        prompt.format(folder=folder, framework=framework_name, assertions=assertions),
        encoding="utf-8",
    )
    (folder / "pyproject.toml").write_text(CONFIG, encoding="utf-8")
    (folder / ".runner").write_text(f"{framework}\n", encoding="utf-8")
    check = folder / "check"
    # The uv --with interpreter used for staging is not a lasting workspace path.
    check.write_text(
        f"""#!/bin/sh
set -eu
cd "$(dirname "$0")"
exec uv run --project {shlex.quote(str(REPO))} --locked \\
    --with pytest==9.2.0 --with pytest-asyncio==1.5.0 \\
    python -B {shlex.quote(str(Path(__file__).resolve()))} "$PWD" --check
""",
        encoding="utf-8",
    )
    check.chmod(0o700)


def _check_output(
    command: list[str], folder: Path, output: Path, env: dict[str, str]
) -> int:
    with output.open("wb") as stream:
        try:
            proc = subprocess.run(  # noqa: S603 - fixed CLI commands, no shell
                command,
                cwd=folder,
                env=env,
                stdout=stream,
                stderr=subprocess.STDOUT,
                timeout=15,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return 124
    return proc.returncode if proc.returncode >= 0 else 128 - proc.returncode


def _check(folder: Path, ty: str) -> int:
    framework = (folder / ".runner").read_text(encoding="utf-8").strip()
    source = (folder / TEST).read_bytes()
    n = 1
    while (attempt := folder / f".attempt{n}").exists():
        n += 1
    attempt.mkdir()
    (attempt / "source.txt").write_bytes(source)
    env = {
        **os.environ,
        "PYTHONPATH": str(REPO),
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "RAYON_NUM_THREADS": "2",
        "TMPDIR": str(folder.parents[1] / "tmp"),
    }
    types = attempt / "types"
    run = attempt / "run"
    type_rc = _check_output(
        [
            ty,
            "check",
            "--python",
            sys.executable,
            "--extra-search-path",
            str(REPO),
            "--output-format",
            "concise",
            TEST,
        ],
        folder,
        types,
        env,
    )
    run_rc = _check_output(
        [sys.executable, "-m", *COMMANDS[framework], TEST], folder, run, env
    )
    (attempt / "status").write_text(f"{type_rc} {run_rc}\n", encoding="utf-8")
    for report in (types, run):
        print(f"==> {report.relative_to(folder)} <==", flush=True)
        with report.open(encoding="utf-8", errors="replace") as stream:
            sys.stdout.writelines(islice(stream, 100))
        print()
    return int(bool(type_rc or run_rc))


def _restore(folder: Path, job_id: str, statuses: list[str]) -> None:
    for n, status in enumerate(statuses, 1):
        attempt = folder / f".attempt{n}"
        attempt.mkdir()
        source = BASELINE / job_id / f"attempt{n}.py.txt"
        shutil.copyfile(source, attempt / "source.txt")
        (attempt / "status").write_text(f"{status}\n", encoding="utf-8")
        # Only exit codes and source snapshots are archived, not the CLI output.
        for name in ("types", "run"):
            (attempt / name).touch()
    shutil.copyfile(folder / f".attempt{len(statuses)}/source.txt", folder / TEST)


def _stage_frozen(root: Path, jobs: list[Job], *, first: bool) -> None:
    shutil.copyfile(BASELINE / "jobs.json", root / "jobs.json")
    prompt = (ROOT / "prompt.txt").read_text(encoding="utf-8")
    (root / "prompt.txt").write_text(prompt, encoding="utf-8")
    history = TypeAdapter(dict[str, list[str]]).validate_json(
        (BASELINE / "checks.json").read_bytes()
    )
    shutil.copyfile(BASELINE / "usage.json", root / "usage.json")
    for job in jobs:
        job_id = job["id"]
        folder = root / "work" / job_id
        _workspace(folder, job, prompt, classic=False)
        statuses = history[job_id]
        _restore(folder, job_id, statuses[:1] if first else statuses)


def _stage_fresh(
    root: Path, jobs: list[Job], mode: GuidanceMode, *, classic: bool
) -> None:
    by_framework = guidance_files(mode, classic=classic)
    fresh_jobs: list[FreshJob] = [{**job, "guidance": mode} for job in jobs]
    (root / "jobs.json").write_text(
        json.dumps(fresh_jobs, indent=2) + "\n", encoding="utf-8"
    )
    prompt = (ROOT / "guides/fresh-prompt.txt").read_text(encoding="utf-8")
    (root / "prompt.txt").write_text(prompt, encoding="utf-8")
    for job in jobs:
        folder = root / "work" / job["id"]
        _workspace(
            folder, job, prompt, classic=classic, files=by_framework[job["framework"]]
        )
    freeze_guidance(root, mode, classic=classic)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", metavar="RUN", type=Path)
    parser.add_argument("--frozen", action="store_true", help="restore checked suites")
    parser.add_argument(
        "--first", action="store_true", help="restore first checks only (with --frozen)"
    )
    parser.add_argument(
        "--guidance",
        choices=MODES,
        help="fresh author guidance (default: product; incompatible with --frozen)",
    )
    parser.add_argument("--check", action="store_true", help=argparse.SUPPRESS)
    options = parser.parse_args()
    root = options.run.absolute()
    if options.guidance is not None and (
        options.frozen or options.first or options.check
    ):
        parser.error("--guidance applies only to fresh staging")
    if options.check:
        root = root.resolve()
        ty = shutil.which("ty")
        if ty is None:
            parser.error("ty not found; sync the checkout's locked dev dependencies")
        if not (root / TEST).is_file():
            parser.error(f"write {TEST} before running ./check")
        return _check(root, ty)
    if options.first and not options.frozen:
        parser.error("--first requires --frozen")
    classic = not hasattr(snektest, "cases")
    if options.frozen and classic:
        parser.error(
            "frozen replay requires a Snektest redesign checkout with @cases, "
            "direct fixtures and native assertions; use that checkout or omit --frozen"
        )

    if not options.frozen and root.resolve().is_relative_to(REPO):
        parser.error("fresh run directory must be outside the benchmark checkout")
    try:
        root.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        parser.error(f"run directory already exists: {root}")
    root = root.resolve()
    (root / "work").mkdir()
    (root / "tmp").mkdir()
    jobs = TypeAdapter(list[Job]).validate_json((BASELINE / "jobs.json").read_bytes())
    if options.frozen:
        _stage_frozen(root, jobs, first=bool(options.first))
    else:
        mode = TypeAdapter(GuidanceMode).validate_python(options.guidance or "product")
        _stage_fresh(root, jobs, mode, classic=classic)
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Stage standalone consumer workspaces. Run via uv run --locked python."""

lazy import argparse
lazy import itertools
lazy import json
lazy import os
lazy import shlex
lazy import shutil
lazy import subprocess
lazy import sys
lazy from pathlib import Path

lazy from ._author_guidance import AuthorGuidance

ROOT = Path(__file__).resolve().parent
SCENARIOS = ROOT / "scenarios"
MODELS = {
    "sol": "openai/gpt-6.2-sol",
    "luna": "openai/gpt-6-luna",
    "terra": "openai/gpt-6.1-terra",
}
FRAMEWORKS = ("classic", "pytest", "context", "direct", "plan")
TASKS = ("auth", "pool", "repo")
TEST = "test_solution.py"
CONFIG = """[tool.ty.rules]
all = "error"
[tool.ty.analysis]
strict-equality-semantics = true
strict-generic-narrowing = true
"""
PYTEST = """[tool.pytest.ini_options]
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "session"
asyncio_default_test_loop_scope = "session"
"""


def cases(*, hybrid: bool = False) -> list[tuple[str, str, str]]:
    return list(itertools.product(TASKS, ("hybrid",) if hybrid else FRAMEWORKS, MODELS))


def prepare(folder: Path, task: str, framework: str, extras: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    spec = SCENARIOS / task
    prompts = ROOT / "prompts"
    guide = (prompts / f"{framework}.md").read_text()
    if framework != "pytest":
        assertions = (prompts / "assertions.md").read_text()
        guide += "\n" + (
            assertions.replace("from snektest:", "from hybrid:")
            if framework == "hybrid"
            else assertions
        )
    (folder / "GUIDE.md").write_text(guide)
    shutil.copyfile(spec / "spec.md", folder / "SPEC.md")
    shutil.copyfile(spec / "subject.py.txt", folder / "subject.py")
    modules = {framework}
    if framework == "hybrid":
        modules.update(("direct", "plan"))
    if modules & {"direct", "context"}:
        modules.add("_cases")
    for template in (ROOT / "frameworks").glob("*.txt"):
        if template.name.split(".")[0] in modules:
            shutil.copyfile(template, folder / template.stem)
    pytest = framework == "pytest"
    (folder / "pyproject.toml").write_text(CONFIG + (PYTEST if pytest else ""))
    command = "pytest -q -p pytest_asyncio.plugin" if pytest else "snektest"
    python = shlex.quote(sys.executable)
    ty = shlex.quote(str(Path(sys.executable).with_name("ty")))
    script = f"""#!/bin/sh
set -eu
export PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH={shlex.quote(str(extras))}
export RAYON_NUM_THREADS=2
n=1
while [ -d ".attempt$n" ]; do n=$((n+1)); done
dir=".attempt$n"
test -f {TEST}
mkdir "$dir"
cp {TEST} "$dir/source.txt"
type_rc=0
run_rc=0
timeout 15 {ty} check --python {python} --output-format concise {TEST} > "$dir/types" 2>&1 || type_rc=$?
timeout 15 {python} -m {command} {TEST} > "$dir/run" 2>&1 || run_rc=$?
printf '%s %s\\n' "$type_rc" "$run_rc" > "$dir/status"
head -100 "$dir/types" "$dir/run"
exit $((type_rc || run_rc))
"""
    check = folder / "check"
    check.write_text(script)
    check.chmod(0o700)


TIMED_OUT = 124


def invoke(folder: Path, extras: Path, args: list[str]) -> tuple[int, str]:
    env = {
        **os.environ,
        "PYTHONPATH": str(extras),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
        "RAYON_NUM_THREADS": "2",
    }
    try:
        proc = subprocess.run(  # noqa: S603 - fixed CLI commands, reviewed benchmark data
            args,
            cwd=folder,
            env=env,
            timeout=12,
            capture_output=True,
            text=True,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return TIMED_OUT, "timeout"
    return proc.returncode, proc.stdout + proc.stderr


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("extras", type=Path)
    parser.add_argument("--hybrid", action="store_true")
    parser.add_argument(
        "--historical", action="store_true", help="use original author guidance"
    )
    opt = parser.parse_args()
    work = Path(opt.work).resolve()
    extras = Path(opt.extras).resolve()
    if not (extras / "pytest_asyncio").is_dir():
        parser.error("install pytest-asyncio into extras first")
    work.mkdir(parents=True, exist_ok=False)
    guidance = AuthorGuidance(work, historical=opt.historical)
    prompt = (ROOT / "prompts/author.md").read_text()
    jobs = []
    for i, (task, framework, model) in enumerate(cases(hybrid=opt.hybrid)):
        folder = work / f"job{i:02}"
        prepare(folder, task, framework, extras)
        jobs.append(
            {
                "id": folder.name,
                "model": MODELS[model],
                "task": guidance.task(folder, framework, prompt.format(folder=folder)),
            }
        )
    guidance.record()
    (work / "jobs.json").write_text(json.dumps(jobs, indent=2))


if __name__ == "__main__":
    main()

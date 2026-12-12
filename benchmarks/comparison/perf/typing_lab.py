"""Replay isolated typing edits under strict ty and both real runtimes."""

lazy import json
lazy import re
lazy import subprocess
lazy import sys
lazy from dataclasses import dataclass
lazy from importlib.metadata import distribution
lazy from pathlib import Path

lazy from benchmarks.comparison.perf.workloads import RUNNERS, Runner, runner_command


@dataclass(frozen=True)
class Scenario:
    name: str
    edits: tuple[tuple[str, str], ...] = ()
    snektest_rule: str | None = None
    pytest_rule: str | None = None
    collect_code: int = 0
    run_code: int = 1


SCENARIOS = (
    Scenario("valid", run_code=0),
    Scenario("wrong-row-type", (("2, 5", '"2", 5'),), "invalid-argument-type"),
    Scenario(
        "missing-row-argument",
        (("2, 5", "2,"),),
        "missing-argument",
        collect_code=2,
        run_code=2,
    ),
    Scenario(
        "incompatible-fixture",
        (("AsyncGenerator[int]", "AsyncGenerator[str]"), ("yield 3", 'yield "3"')),
        "invalid-assignment",
    ),
    Scenario(
        "renamed-fixture",
        (("async def bias()", "async def renamed_bias()"),),
        "unresolved-reference",
    ),
    Scenario(
        "invalid-operator",
        (("bias_value + amount", "bias_value + str(amount)"),),
        "unsupported-operator",
        "unsupported-operator",
    ),
)

DATA = Path(__file__).with_name("typing")
SELECTOR = "test_add[small]"


def _command(
    command: list[str], cwd: Path, env: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 -- arguments built in this module, no shell
        command,
        cwd=cwd,
        env=env,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=60,
        check=False,
    )


def _materialize(folder: Path, runner: Runner, scenario: Scenario) -> str:
    name = "test_snek.py" if runner == "snektest" else "test_pt.py"
    source = (DATA / f"{name}.txt").read_text(encoding="utf-8")
    for old, new in scenario.edits:
        if source.count(old) != 1:
            message = f"{scenario.name}/{name}: {old!r} is not a unique edit"
            raise ValueError(message)
        source = source.replace(old, new, 1)
    (folder / name).write_text(source, encoding="utf-8")
    return name


def _validate_ty(
    result: subprocess.CompletedProcess[str], runner: Runner, scenario: Scenario
) -> tuple[bool, list[str]]:
    rules = [str(m[1]) for m in re.finditer(r"\berror\[([a-z0-9-]+)\]", result.stdout)]
    expected = scenario.snektest_rule if runner == "snektest" else scenario.pytest_rule
    if expected is None:
        return result.returncode == 0 and not rules, rules
    allowed = {expected}
    if scenario.name == "renamed-fixture":
        allowed.add("unsound-assignment")  # cascade from the unresolved call
    return result.returncode == 1 and expected in rules and set(rules) <= allowed, rules


def run_lab(root: Path, checkout: Path, env: dict[str, str], ty: str) -> bool:
    """Return whether the paired observations match the frozen probe design."""
    check = [
        ty,
        "check",
        "--no-progress",
        "--color",
        "never",
        "--output-format",
        "concise",
        "--python",
        sys.executable,
        "--python-version",
        "3.15",
        "--extra-search-path",
        str(checkout),
        "--config-file",
        str(DATA / "strict.toml"),
    ]
    # uv --with can put extras in a separate site-packages directory via a
    # .pth file. ty's environment discovery need not follow that file.
    extra_roots = {
        str(distribution(name).locate_file("")) for name in ("pytest", "pytest-asyncio")
    }
    for path in sorted(extra_roots):
        check.extend(("--extra-search-path", path))
    records = []
    print("\nTyping probe                 framework  ty  collect  run  rules")
    for scenario in SCENARIOS:
        folder = root / scenario.name
        folder.mkdir(parents=True)
        for runner in RUNNERS:
            filename = _materialize(folder, runner, scenario)
            runtime = runner_command(runner, loop="session")
            target = f"{filename}::{SELECTOR}" if scenario.name == "valid" else filename
            analysis = _command([*check, filename], folder, env)
            collect = _command([*runtime, "--collect-only", filename], folder, env)
            execute = _command([*runtime, target], folder, env)
            static_ok, rules = _validate_ty(analysis, runner, scenario)
            collection_ok = collect.returncode == scenario.collect_code and (
                scenario.collect_code != 0
                or f"{filename}::{SELECTOR}" in collect.stdout
            )
            run_ok = execute.returncode == scenario.run_code and (
                scenario.run_code != 0
                or re.search(r"\b1 passed\b", execute.stdout) is not None
            )
            ok = static_ok and collection_ok and run_ok
            records.append(
                {
                    "scenario": scenario.name,
                    "framework": runner,
                    "ok": ok,
                    "rules": rules,
                    "ty_exit": analysis.returncode,
                    "collect_exit": collect.returncode,
                    "run_exit": execute.returncode,
                    **(
                        {}
                        if ok
                        else {
                            "unexpected_output": [
                                result.stdout for result in (analysis, collect, execute)
                            ]
                        }
                    ),
                }
            )
            print(
                f"{scenario.name:28} {runner:10} {analysis.returncode:2} "
                f" {collect.returncode:7} {execute.returncode:4}  {', '.join(rules) or '—'}"
                + (" (unexpected)" if not ok else "")
            )
    (root / "results.json").write_text(
        json.dumps(records, indent=2) + "\n", encoding="utf-8"
    )
    return all(record["ok"] for record in records)

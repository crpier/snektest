"""Compare fresh Snektest and pytest CLI processes on paired synthetic suites."""

lazy import argparse
lazy import hashlib
lazy import json
lazy import os
lazy import platform
lazy import random
lazy import re
lazy import shutil
lazy import signal
lazy import statistics
lazy import subprocess
lazy import sys
lazy import tempfile
lazy import time
lazy from contextlib import suppress
lazy from dataclasses import asdict, dataclass
lazy from pathlib import Path
lazy from typing import BinaryIO, cast

lazy from benchmarks.comparison.perf.typing_lab import run_lab
lazy from benchmarks.comparison.perf.workloads import WORKLOADS, Cell, cells, generate

CHECKOUT = Path(__file__).resolve().parents[2]
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
PROBE = """
lazy import json
lazy import sys
lazy from importlib.metadata import version
lazy from pathlib import Path
lazy import snektest

if not snektest.__file__ or Path(snektest.__file__).resolve().parent != Path(sys.argv[1]) / 'snektest':
    raise SystemExit('Could not import Snektest from this checkout')
if not callable(getattr(snektest, 'cases', None)) or hasattr(snektest, 'load_fixture'):
    raise SystemExit('Requires a checkout with the redesigned Snektest API '
                     '(@test, @cases/.case and direct fixtures). '
                     'The benchmark-only checkout does not implement that API.')
print(json.dumps({'python': sys.version, 'snektest': snektest.__version__,
                  **{name: version(name) for name in sys.argv[2:]}}))
"""


@dataclass(frozen=True)
class Sample:
    workload: str
    cell: str
    round: int
    order: int
    expected_count: int
    count: int | None
    wall_ns: int
    peak_rss_kib: int
    returncode: int
    summary_line: str
    failure_output: dict[str, str] | None = None

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and self.count == self.expected_count


def _environment() -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("PYTHON", "PYTEST", "TY_")) and k != "FORCE_COLOR"
    }
    env.update(
        PYTHONPATH=str(CHECKOUT),
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
        NO_COLOR="1",
        COLUMNS="100",
    )
    return env


def _probe(env: dict[str, str], *, asyncio: bool) -> dict[str, str]:
    packages = ["pytest", *(["pytest-asyncio"] if asyncio else [])]
    result = subprocess.run(  # noqa: S603 -- arguments built in this module, no shell
        [sys.executable, "-c", PROBE, str(CHECKOUT), *packages],
        env=env,
        cwd=CHECKOUT.parent,
        capture_output=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    if result.returncode:
        message = (
            result.stderr.strip() + "\nUse the pinned uv invocation in PERFORMANCE.md."
        )
        raise ValueError(message)
    versions = cast("dict[str, str]", json.loads(result.stdout))
    digest = hashlib.sha256()
    package = CHECKOUT / "snektest"
    for path in sorted([*package.rglob("*.py"), *package.rglob("*.pyi")]):
        digest.update(path.relative_to(CHECKOUT).as_posix().encode() + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    versions["snektest_python_sources_sha256"] = digest.hexdigest()
    return versions


def _tail(stream: BinaryIO) -> str:
    size = stream.seek(0, os.SEEK_END)
    stream.seek(max(0, size - 65_536))
    return ANSI.sub("", stream.read().decode(encoding="utf-8", errors="replace"))


def _check_selected_row(cell: Cell, env: dict[str, str]) -> None:
    result = subprocess.run(  # noqa: S603 -- arguments built in workloads.py, no shell
        [*cell.command[:-1], "--collect-only", cell.workload.target],
        cwd=cell.cwd,
        env=env,
        encoding="utf-8",
        capture_output=True,
        timeout=60,
        check=False,
    )
    if result.returncode != 0 or cell.workload.target not in ANSI.sub(
        "", result.stdout
    ):
        message = f"{cell.name} did not collect {cell.workload.target}:\n{result.stdout}{result.stderr}"
        raise ValueError(message)


def _measure(cell: Cell, env: dict[str, str], order: int, round_no: int) -> Sample:
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        start = time.perf_counter_ns()
        with subprocess.Popen(  # noqa: S603 -- arguments built in workloads.py, no shell
            cell.command,
            cwd=cell.cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=stdout,
            stderr=stderr,
        ) as process:
            try:
                _, status, usage = os.wait4(process.pid, 0)
                elapsed = time.perf_counter_ns() - start
            except BaseException:
                # Avoid Popen.kill()/poll(), which could reap before our wait4.
                with suppress(ProcessLookupError):
                    os.kill(process.pid, signal.SIGKILL)
                _, status, _ = os.wait4(process.pid, 0)
                process.returncode = os.waitstatus_to_exitcode(status)
                raise
            process.returncode = returncode = os.waitstatus_to_exitcode(status)

        output = _tail(stdout)
        lines = [text for raw in output.splitlines() if (text := raw.strip(" ─━═-=\t"))]
        line = lines[-1] if lines else ""
        pattern = (
            r"(\d+) tests? collected(?: in \d+(?:\.\d+)?s)?"
            if cell.workload.collect
            else r"(\d+) passed(?:, \d+ warnings?)? in \d+(?:\.\d+)?s"
        )
        match = re.fullmatch(pattern, line)
        count = int(match[1]) if match else None
        details = None
        if returncode != 0 or count != cell.workload.count:
            details = {"stdout_tail": output, "stderr_tail": _tail(stderr)}
        return Sample(
            cell.workload.name,
            cell.name,
            round_no,
            order,
            cell.workload.count,
            count,
            elapsed,
            usage.ru_maxrss,
            returncode,
            line,
            details,
        )


type Statistics = dict[str, int | float]
type RunSummary = dict[str, dict[str, dict[str, Statistics]]]


def _stats(values: list[float]) -> Statistics:
    if not values:
        return {"n": 0}
    median = statistics.median(values)
    return {
        "n": len(values),
        "median": median,
        "mad": statistics.median(abs(value - median) for value in values),
        "min": min(values),
        "max": max(values),
    }


def _summary(groups: list[list[Cell]], samples: list[Sample]) -> RunSummary:
    report: RunSummary = {}
    for group in groups:
        name = group[0].workload.name
        reference = {
            s.round: s
            for s in samples
            if s.ok and s.round and s.workload == name and s.cell == "snektest"
        }
        report[name] = {}
        for cell in group:
            rounds = {
                s.round: s
                for s in samples
                if s.ok and s.round and s.workload == name and s.cell == cell.name
            }
            wall = _stats([s.wall_ns / 1e6 for s in rounds.values()])
            rss = _stats([s.peak_rss_kib / 1024 for s in rounds.values()])
            entry = {"wall_ms": wall, "peak_rss_mib": rss}
            if cell.name != "snektest":
                paired = sorted(rounds.keys() & reference.keys())
                entry["paired_wall_ratio_vs_snektest"] = _stats(
                    [rounds[i].wall_ns / reference[i].wall_ns for i in paired]
                )
                entry["paired_rss_ratio_vs_snektest"] = _stats(
                    [rounds[i].peak_rss_kib / reference[i].peak_rss_kib for i in paired]
                )
            report[name][cell.name] = entry
            if rounds:
                print(
                    f"{name:22} {cell.name:21} n={wall['n']}: "
                    f"{wall['median']:.2f} ± {wall['mad']:.2f} ms, "
                    f"{rss['median']:.2f} ± {rss['mad']:.2f} MiB (median ± MAD)"
                )
    return report


def _write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _run_rounds(
    output: Path,
    groups: list[list[Cell]],
    env: dict[str, str],
    *,
    rounds: int,
    seed: int,
) -> bool:
    rng = random.Random(seed)
    samples: list[Sample] = []
    try:
        with (output / "samples.jsonl").open("w", encoding="utf-8", buffering=1) as raw:
            for round_no in range(rounds + 1):
                for group in rng.sample(groups, len(groups)):
                    for cell in rng.sample(group, len(group)):
                        sample = _measure(cell, env, len(samples) + 1, round_no)
                        samples.append(sample)
                        raw.write(
                            json.dumps(
                                asdict(sample)
                                | {"ok": sample.ok, "warmup": round_no == 0}
                            )
                            + "\n"
                        )
                        if not sample.ok:
                            print(
                                f"Invalid sample {sample.order}: {cell.workload.name} / {cell.name}; see samples.jsonl",
                                file=sys.stderr,
                            )
    finally:
        _write_json(output / "summary.json", _summary(groups, samples))
    return all(sample.ok for sample in samples)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "output", type=Path, help="new output directory outside this checkout"
    )
    parser.add_argument(
        "--rounds",
        type=int,
        default=7,
        help="measured rounds after one warmup (default: 7)",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=2026,
        help="paired order randomization seed (default: 2026)",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--typing", action="store_true", help="also run the strict typing lab"
    )
    mode.add_argument(
        "--typing-only",
        action="store_true",
        help="run the strict typing lab without timing",
    )
    parser.add_argument(
        "--only",
        nargs="+",
        choices=[w.name for w in WORKLOADS],
        help="limit timed workloads",
    )
    args = parser.parse_args()
    if (
        sys.platform != "linux"
        or sys.implementation.name != "cpython"
        or sys.version_info[:2] != (3, 15)
    ):
        parser.error(
            "requires Linux with CPython 3.15 (wait4 RSS units are platform-specific)"
        )
    if args.rounds < 1:
        parser.error("--rounds must be at least one")
    if args.typing_only and args.only:
        parser.error(
            "--only selects timing workloads, so cannot be combined with --typing-only"
        )
    output = args.output.resolve()
    if output.exists() or output.is_relative_to(CHECKOUT):
        parser.error("output must be a new directory outside this checkout")

    return _run(args, output, parser)


def _run(
    args: argparse.Namespace, output: Path, parser: argparse.ArgumentParser
) -> int:
    selected = (
        []
        if args.typing_only
        else [w for w in WORKLOADS if not args.only or w.name in args.only]
    )
    env = _environment()
    typing = args.typing or args.typing_only
    ty = shutil.which("ty") if typing else None
    if typing and ty is None:
        parser.error(
            "ty not found on PATH; use the project's locked dev group via uv run"
        )

    try:
        runtime = _probe(env, asyncio=typing or any(w.asyncio for w in selected))
        if ty is not None:
            runtime["ty"] = subprocess.check_output(  # noqa: S603 -- checker located on PATH, no shell
                [ty, "--version"],
                encoding="utf-8",
                env=env,
                timeout=60,
            ).strip()
        output.mkdir(parents=True)
        (output / "pyproject.toml").write_text(
            "[tool.pytest.ini_options]\n", encoding="utf-8"
        )
        root = output / "synthetic"
        groups = [cells(w, root) for w in selected]
        _write_json(
            output / "manifest.json",
            {
                "runtime": runtime,
                "system": platform.system(),
                "architecture": platform.machine(),
                "kernel": platform.release(),
                "logical_cpus": os.cpu_count(),
                "rounds": args.rounds if groups else 0,
                "seed": args.seed,
                "typing_lab": typing,
                "cells": [
                    asdict(c)
                    | {
                        "cwd": c.cwd.relative_to(output).as_posix(),
                        "command": ["python", *c.command[1:]],
                    }
                    for group in groups
                    for c in group
                ],
            },
        )
        valid = True
        if groups:
            generate(root, {w.suite for w in selected})
            for group in groups:
                for cell in group:
                    if "::" in cell.workload.target:
                        _check_selected_row(cell, env)
            valid = _run_rounds(output, groups, env, rounds=args.rounds, seed=args.seed)
        if ty is not None:
            valid = run_lab(output / "typing", CHECKOUT, env, ty) and valid
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.error(str(error))
    print(f"Results: {output}")
    return int(not valid)


if __name__ == "__main__":
    raise SystemExit(main())

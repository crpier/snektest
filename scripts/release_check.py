"""Run the repository's complete release-health gate."""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from time import monotonic

_RELEASE_STAGES = (
    "lock",
    "format",
    "lint",
    "types",
    "dependency-audit",
    "tests-with-coverage",
    "coverage-threshold",
    "tests-forced-lazy-imports",
)
_ROOT = Path(__file__).resolve().parent.parent


async def _run_command(
    stage: str,
    command: Sequence[str],
    *,
    environment: Mapping[str, str] | None = None,
) -> int:
    """Run one gate command without a shell so every platform sees the same argv."""
    print(f"==> {stage}", flush=True)
    started_at = monotonic()
    process = await asyncio.create_subprocess_exec(
        *command,
        cwd=_ROOT,
        env=environment,
    )
    exit_code = await process.wait()
    print(f"<== {stage} ({monotonic() - started_at:.2f}s)", flush=True)
    return exit_code


async def _run_release_gate() -> int:
    for stage, command in (
        ("lock", ("uv", "lock", "--check")),
        ("format", ("uv", "run", "--locked", "ruff", "format", "--check", ".")),
        ("lint", ("uv", "run", "--locked", "ruff", "check", ".")),
        ("types", ("uv", "run", "--locked", "ty", "check")),
        ("coverage reset", ("uv", "run", "--locked", "coverage", "erase")),
    ):
        if exit_code := await _run_command(stage, command):
            return exit_code

    with tempfile.TemporaryDirectory(prefix="snektest-audit-") as audit_directory:
        requirements = Path(audit_directory) / "requirements.txt"
        for stage, command in (
            (
                "dependency-audit export",
                (
                    "uv",
                    "export",
                    "--quiet",
                    "--locked",
                    "--no-dev",
                    "--no-emit-project",
                    "--format",
                    "requirements-txt",
                    "--output-file",
                    str(requirements),
                ),
            ),
            (
                "dependency-audit",
                (
                    "uv",
                    "run",
                    "--locked",
                    "pip-audit",
                    "--requirement",
                    str(requirements),
                    "--progress-spinner",
                    "off",
                ),
            ),
        ):
            if exit_code := await _run_command(stage, command):
                return exit_code

    coverage_environment = dict(os.environ)
    coverage_environment.update(
        {
            "COVERAGE_FILE": str(_ROOT / ".coverage"),
            "COVERAGE_PROCESS_START": str(_ROOT / "pyproject.toml"),
        }
    )
    for stage, command in (
        (
            "tests-with-coverage",
            (
                "uv",
                "run",
                "--locked",
                "coverage",
                "run",
                "-m",
                "snektest",
                "tests",
                "--durations",
                "10",
            ),
        ),
        (
            "coverage combine",
            ("uv", "run", "--locked", "coverage", "combine", "--quiet"),
        ),
        (
            "coverage-threshold",
            ("uv", "run", "--locked", "coverage", "report"),
        ),
    ):
        if exit_code := await _run_command(
            stage,
            command,
            environment=coverage_environment,
        ):
            return exit_code
    return await _run_command(
        "tests-forced-lazy-imports",
        (
            "uv",
            "run",
            "--locked",
            "python",
            "-X",
            "lazy_imports=all",
            "-m",
            "snektest",
            "tests",
            "--durations",
            "10",
        ),
        environment={**os.environ, "PYTHON_LAZY_IMPORTS": "all"},
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Run the gate, or list its stable user-visible stages with `--list`."""
    arguments = tuple(sys.argv[1:] if argv is None else argv)
    if arguments == ("--list",):
        print("\n".join(_RELEASE_STAGES))
        return 0
    if arguments:
        print("Usage: release_check.py [--list]", file=sys.stderr)
        return 2
    return asyncio.run(_run_release_gate())


if __name__ == "__main__":
    raise SystemExit(main())

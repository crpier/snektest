"""Freeze and validate fresh comparison inputs independently of author outputs."""

lazy import json
lazy import re
lazy from hashlib import file_digest, sha256
lazy from pathlib import Path
lazy from typing import Any

lazy import snektest
lazy from benchmarks.comparison.report_data import Job, read_jobs

MODES = ("product", "matched", "plain", "skill-only", "docs-only")
VERSION = 1
OUTPUT_DIRS = {
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".hypothesis",
    ".snektest",
}
PYTEST_PACKAGES = {"pytest": "9.2.0", "pytest-asyncio": "1.5.0"}


def _hash(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        msg = "expected a regular staged file"
        raise ValueError(msg)
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def fingerprint(record: object) -> str:
    data = json.dumps(record, sort_keys=True, separators=(",", ":")).encode()
    return sha256(data).hexdigest()


def _files(folder: Path) -> dict[str, str]:
    files: dict[str, str] = {}
    for directory, children, names in folder.walk():
        relative = directory.relative_to(folder)
        children[:] = [
            name
            for name in children
            if name not in OUTPUT_DIRS
            and not (
                directory == folder and re.fullmatch(r"\.attempt[1-9][0-9]*", name)
            )
        ]
        if any((directory / name).is_symlink() for name in children):
            msg = "expected ordinary staged directories"
            raise ValueError(msg)
        for name in names:
            if directory == folder and name == "test_solution.py":
                continue
            item = directory / name
            files[(relative / name).as_posix()] = _hash(item)
    return files


def _condition(root: Path) -> str | None:
    rows = json.loads((root / "jobs.json").read_bytes())
    if not any("guidance" in row for row in rows):
        return None
    mode = rows[0].get("guidance")
    if (
        not isinstance(mode, str)
        or mode not in MODES
        or any(row.get("guidance") != mode for row in rows)
    ):
        msg = "jobs.json has missing, mixed or invalid guidance conditions"
        raise ValueError(msg)
    return mode


def _workspace_record(
    folder: Path, job: Job, mode: str, *, classic: bool
) -> dict[str, Any]:
    if folder.is_symlink() or not folder.is_dir():
        msg = f"{job.id}: missing or invalid staged workspace"
        raise ValueError(msg)
    try:
        files = _files(folder)
    except OSError, ValueError:
        msg = f"{job.id}: could not fingerprint staged files"
        raise ValueError(msg) from None
    if (
        not {
            "prompt.txt",
            "check",
            "subject.py",
            "SPEC.md",
            "pyproject.toml",
            ".runner",
        }
        <= files.keys()
    ):
        msg = f"{job.id}: missing staged inputs"
        raise ValueError(msg)
    snektest = job.framework == "snektest"
    has_skill = (snektest and mode in {"product", "matched", "skill-only"}) or (
        not snektest and mode == "matched"
    )
    skill_path = f".agents/skills/{job.framework}/SKILL.md"
    staged_skills = {name for name in files if name.endswith("/SKILL.md")}
    if staged_skills != ({skill_path} if has_skill else set()):
        msg = f"{job.id}: staged skills do not match the guidance condition"
        raise ValueError(msg)
    skill = (
        ("official" if snektest and not classic else "benchmark-authored")
        if has_skill
        else None
    )
    return {
        "framework": job.framework,
        "skill_available": has_skill,
        "skill_source": skill,
        "files": files,
    }


def _manifest(
    root: Path, jobs: list[Job], mode: str, *, classic: bool, snektest_version: str
) -> dict[str, Any]:
    work = root / "work"
    if work.is_symlink() or {item.name for item in work.iterdir()} != {
        job.id for job in jobs
    }:
        msg = "work directory does not match the staged job IDs"
        raise ValueError(msg)
    shared = {name: _hash(root / name) for name in ("jobs.json", "prompt.txt")}
    return {
        "schema_version": VERSION,
        "mode": mode,
        "classic": classic,
        "candidates": {
            "snektest": {"snektest": snektest_version},
            "pytest": PYTEST_PACKAGES,
        },
        "shared": shared,
        "jobs": {
            job.id: _workspace_record(work / job.id, job, mode, classic=classic)
            for job in jobs
        },
    }


def freeze_guidance(root: Path, mode: str, *, classic: bool) -> None:
    jobs = read_jobs(root)
    if mode != _condition(root):
        msg = "jobs.json guidance does not match the requested condition"
        raise ValueError(msg)
    manifest = _manifest(
        root, jobs, mode, classic=classic, snektest_version=snektest.__version__
    )
    with (root / "guidance.json").open("x", encoding="utf-8") as handle:
        handle.write(json.dumps(manifest, indent=2, sort_keys=True) + "\n")


def validate_guidance(root: Path) -> dict[str, Any] | None:
    """Return verified fresh provenance, or None for an unmarked legacy run."""
    mode = _condition(root)
    path = root / "guidance.json"
    if path.is_symlink():
        msg = "guidance.json must be a regular file"
        raise ValueError(msg)
    if mode is None and not path.exists():
        return None
    if mode is None or not path.is_file():
        msg = "guidance.json and jobs.json guidance markers must both be present"
        raise ValueError(msg)
    saved = json.loads(path.read_bytes())
    if (
        not isinstance(saved, dict)
        or type(saved.get("schema_version")) is not int
        or saved["schema_version"] != VERSION
        or saved.get("mode") != mode
        or type(saved.get("classic")) is not bool
    ):
        msg = "invalid guidance.json schema or condition"
        raise ValueError(msg)
    version = saved["candidates"]["snektest"]["snektest"]
    if not isinstance(version, str) or not re.fullmatch(
        r"[a-zA-Z0-9.+!_-]{1,100}", version
    ):
        msg = "invalid Snektest version in guidance.json"
        raise ValueError(msg)
    current = _manifest(
        root, read_jobs(root), mode, classic=saved["classic"], snektest_version=version
    )
    if current != saved:
        msg = "staged guidance drift: guidance.json does not match the current inputs"
        raise ValueError(msg)
    return current

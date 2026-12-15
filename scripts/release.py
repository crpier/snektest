"""Prepare verified release files locally from a trusted Snektest checkout.

The snapshot and subprocess environment prevent accidental workstation leakage;
this is not a sandbox or a content-based secret scanner. Review untracked files
before a dry run, and do not edit the source while the snapshot is being copied.
"""

from __future__ import annotations

lazy import argparse
lazy import hashlib
lazy import io
lazy import os
lazy import re
lazy import shutil
lazy import subprocess
lazy import sys
lazy import tarfile
lazy import tempfile
lazy import zipfile
lazy from collections.abc import Sequence
lazy from email.parser import BytesParser
lazy from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_VERSION_FILES = {
    "snektest/_version.py": "__version__",
    "tests/isolated/test_public_api.py": "_VERSION",
    "tests/meta/test_distribution_artifacts.py": "_VERSION",
}
_NUMBER = r"(?:0|[1-9][0-9]*)"
_STABLE = rf"{_NUMBER}\.{_NUMBER}\.{_NUMBER}"
_PRIVATE_PARTS = {
    ".aws",
    ".cache",
    ".coverage",
    ".credentials",
    ".docker",
    ".env",
    ".envrc",
    ".git",
    ".git-credentials",
    ".gnupg",
    ".hypothesis",
    ".kube",
    ".mypy_cache",
    ".netrc",
    ".npmrc",
    ".pypirc",
    ".pytest_cache",
    ".ruff_cache",
    ".secrets",
    ".ssh",
    ".tox",
    ".venv",
    "__pycache__",
    "_netrc",
    "credentials.json",
    "dist",
    "id_ed25519",
    "id_rsa",
    "secrets",
    "secrets.json",
    "secrets.toml",
    "wheels",
}
_SYSTEM_ENV = (
    "PATH",
    "LANG",
    "LC_ALL",
    "LC_CTYPE",
    "SYSTEMROOT",
    "WINDIR",
    "COMSPEC",
    "PATHEXT",
)


class ReleaseError(Exception):
    """The local release inputs or outputs do not meet the release contract."""


def _git(root: Path, *args: str, data: bytes | None = None) -> bytes:
    # Keep normal global ignore rules, but do not inherit repo overrides or
    # allow Git to refresh the index, run fsmonitor, or fetch missing objects.
    env = {
        key: os.environ[key]
        for key in (*_SYSTEM_ENV, "HOME", "USERPROFILE", "XDG_CONFIG_HOME")
        if key in os.environ
    }
    env.update(
        GIT_OPTIONAL_LOCKS="0", GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1"
    )
    return subprocess.run(  # noqa: S603 -- fixed Git commands, no shell
        ["git", "-c", "core.fsmonitor=false", *args],  # noqa: S607
        cwd=root,
        env=env,
        check=True,
        input=data,
        stdout=subprocess.PIPE,
    ).stdout


def _records(data: bytes) -> list[bytes]:
    return data.split(b"\0")[:-1]


def _private(path: Path) -> bool:
    return any(
        name in _PRIVATE_PARTS
        or name.startswith((".env.", ".coverage."))
        or name.endswith((".pyc", ".pyo", ".pem", ".key", ".p12", ".pfx"))
        for name in map(str.casefold, path.parts)
    )


def _copy_working_tree(root: Path, snapshot: Path) -> None:
    names = _git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    for name in sorted(set(_records(names))):
        path = Path(os.fsdecode(name))
        if _private(path):
            continue
        # Walk outside-in: a deleted tracked directory can have been replaced
        # by a link in the working tree. Never follow it to find a tracked file.
        ancestors = (root / part for part in (*reversed(path.parents), path))
        if any(part.is_symlink() or part.is_junction() for part in ancestors):
            continue
        source = root / path
        if source.is_file():
            target = snapshot / path
            target.parent.mkdir(parents=True, exist_ok=True)
            _ = shutil.copyfile(source, target)
            _ = shutil.copymode(source, target)


def _copy_head(root: Path, snapshot: Path) -> str:
    if _git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all") or any(
        not record.startswith(b"H ")
        for record in _records(_git(root, "ls-files", "-v", "-z"))
    ):
        msg = "--build requires a clean working tree and index (including untracked files)"
        raise ReleaseError(msg)
    head = _git(root, "rev-parse", "--verify", "HEAD").decode("ascii").strip()
    entries: list[tuple[Path, bytes, int]] = []
    for record in _records(_git(root, "ls-tree", "-rz", head)):
        header, name = record.split(b"\t", 1)
        mode, _, oid = header.split()
        path = Path(os.fsdecode(name))
        if mode not in {b"100644", b"100755"} or _private(path):
            msg = f"unsupported tracked path for an exact release snapshot: {path}"
            raise ReleaseError(msg)
        entries.append((path, oid, int(mode, 8) & 0o777))
    # Read actual committed blobs, not archive attributes, smudged worktree
    # files, or an index that can be affected by skip-worktree flags.
    blobs = _git(
        root, "cat-file", "--batch", data=b"".join(oid + b"\n" for _, oid, _ in entries)
    )
    with io.BytesIO(blobs) as stream:
        for path, oid, mode in entries:
            object_header, _, size = stream.readline().rstrip(b"\n").rpartition(b" ")
            if object_header != oid + b" blob":
                msg = f"could not read committed blob for {path}"
                raise ReleaseError(msg)
            target = snapshot / path
            target.parent.mkdir(parents=True, exist_ok=True)
            _ = target.write_bytes(stream.read(int(size)))
            target.chmod(mode)
            _ = stream.read(1)  # Git's separator after each blob
    return head


def _prepare_versions(snapshot: Path, version: str, *, dry_run: bool) -> str:
    expected = rf"{re.escape(version)}\.dev{_NUMBER}" if dry_run else re.escape(version)
    expected_label = f"{version}.devN" if dry_run else version
    changes: dict[Path, str] = {}
    current: str | None = None
    for relative, variable in _VERSION_FILES.items():
        path = snapshot / relative
        text = path.read_text(encoding="utf-8")
        assignments = list(
            re.finditer(rf'^{variable} = "([^"\n]+)"$', text, re.MULTILINE)
        )
        if len(assignments) != 1:
            msg = f"expected one literal {variable} assignment in {relative}"
            raise ReleaseError(msg)
        match = assignments[0]
        pinned = str(match[1])
        current = pinned if current is None else current
        if not re.fullmatch(expected, current):
            msg = f"expected {expected_label} in snektest/_version.py, found {current}"
            raise ReleaseError(msg)
        if pinned != current:
            msg = f"{relative}: expected version pin {current}, found {pinned}"
            raise ReleaseError(msg)
        changes[path] = text[: match.start(1)] + version + text[match.end(1) :]

    changelog = snapshot / "CHANGELOG.md"
    text = changelog.read_text(encoding="utf-8")
    headings = list(re.finditer(r"^## (.+)$", text, re.MULTILINE))
    title = "Unreleased" if dry_run else version
    sections = [index for index, match in enumerate(headings) if match[1] == title]
    if len(sections) != 1 or (
        dry_run and any(match[1] == version for match in headings)
    ):
        msg = (
            f"expected a unique changelog section for {title} and no duplicate release"
        )
        raise ReleaseError(msg)
    index = sections[0]
    heading = headings[index]
    end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
    body = text[heading.end() : end].strip()
    if not body:
        msg = f"changelog section for {title} is empty"
        raise ReleaseError(msg)
    if dry_run:
        changes[changelog] = text[: heading.start(1)] + version + text[heading.end(1) :]
        for path, replacement in changes.items():
            _ = path.write_text(replacement, encoding="utf-8", newline="\n")
    return f"## {version}\n\n{body}\n"


def _fresh_output(path: Path, root: Path) -> Path:
    if path.name in {"", ".."}:
        msg = "--out must name a fresh directory outside the checkout"
        raise ReleaseError(msg)
    target = path.parent.resolve(strict=True) / path.name
    if target.is_relative_to(root) or target.exists() or target.is_symlink():
        msg = "--out must name a fresh directory outside the checkout"
        raise ReleaseError(msg)
    if not target.parent.is_dir():
        msg = "--out must have an existing directory as its parent"
        raise ReleaseError(msg)
    return target


def _stage_environment(work: Path, root: Path) -> dict[str, str]:
    # Allowlist instead of guessing every spelling of a publishing credential.
    # Also isolate uv, Git, Python and Snektest from user config and caches.
    env = {key: os.environ[key] for key in _SYSTEM_ENV if key in os.environ}
    env["PATH"] = os.pathsep.join(
        entry
        for entry in os.get_exec_path()
        if Path(entry).is_absolute() and not Path(entry).resolve().is_relative_to(root)
    )
    for keys, directory in (
        (("HOME", "USERPROFILE"), "home"),
        (("APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME"), "config"),
        (("XDG_CACHE_HOME",), "cache"),
        (("XDG_DATA_HOME",), "data"),
        (("XDG_STATE_HOME",), "state"),
        (("UV_CACHE_DIR",), "uv-cache"),
        (("TMPDIR", "TEMP", "TMP"), "tmp"),
    ):
        path = work / directory
        path.mkdir()
        env.update(dict.fromkeys(keys, str(path)))
    env.update(
        UV_NO_CONFIG="1",
        UV_PYTHON=sys.executable,
        PYTHONUTF8="1",
        PYTHONDONTWRITEBYTECODE="1",
    )
    return env


def _uv(cwd: Path, env: dict[str, str], *args: str, check: bool = True) -> int:
    return subprocess.run(  # noqa: S603 -- trusted local uv, no shell
        ["uv", *args],  # noqa: S607
        cwd=cwd,
        env=env,
        check=check,
    ).returncode


def _verify_archives(artifacts: Path, version: str) -> tuple[Path, Path]:
    stem = f"snektest-{version}"
    wheel = artifacts / f"{stem}-py3-none-any.whl"
    sdist = artifacts / f"{stem}.tar.gz"
    if set(artifacts.iterdir()) != {wheel, sdist}:
        msg = f"expected exactly {wheel.name} and {sdist.name}"
        raise ReleaseError(msg)
    wheel_header = f"{stem}.dist-info/METADATA"
    with zipfile.ZipFile(wheel) as archive:
        if archive.namelist().count(wheel_header) != 1:
            msg = f"{wheel.name}: missing or duplicate METADATA"
            raise ReleaseError(msg)
        wheel_metadata = archive.read(wheel_header)
    with tarfile.open(sdist, "r:gz") as archive:
        members = [member for member in archive if member.name == f"{stem}/PKG-INFO"]
        if len(members) != 1 or not members[0].isfile():
            msg = f"{sdist.name}: missing, duplicate or non-file PKG-INFO"
            raise ReleaseError(msg)
        stream = archive.extractfile(members[0])
        if stream is None:
            msg = f"{sdist.name}: unreadable PKG-INFO"
            raise ReleaseError(msg)
        with stream:
            sdist_metadata = stream.read()
    for artifact, metadata in ((wheel, wheel_metadata), (sdist, sdist_metadata)):
        headers = BytesParser().parsebytes(metadata, headersonly=True)
        for field, expected in (
            ("Name", "snektest"),
            ("Version", version),
            ("Requires-Python", ">=3.15"),
            ("License-Expression", "MIT"),
        ):
            if headers.get_all(field) != [expected]:
                msg = f"{artifact.name}: expected {field}: {expected}"
                raise ReleaseError(msg)
    return wheel, sdist


def _verify_install(
    artifact: Path, version: str, cwd: Path, env: dict[str, str]
) -> None:
    cwd.mkdir()
    venv = cwd / "venv"
    _ = _uv(cwd, env, "venv", str(venv))
    bindir = venv / ("Scripts" if os.name == "nt" else "bin")
    suffix = ".exe" if os.name == "nt" else ""
    python = str(bindir / f"python{suffix}")
    _ = _uv(cwd, env, "pip", "install", "--python", python, str(artifact))
    cli = subprocess.check_output(  # noqa: S603 -- installed console entry point
        [str(bindir / f"snektest{suffix}"), "--version"], cwd=cwd, env=env, text=True
    ).strip()
    imported, location = subprocess.check_output(  # noqa: S603 -- isolated import probe
        [
            python,
            "-I",
            "-c",
            "import snektest; print(snektest.__version__); print(snektest.__file__)",
        ],
        cwd=cwd,
        env=env,
        text=True,
    ).splitlines()
    if (
        cli != f"snektest {version}"
        or imported != version
        or not Path(location).resolve().is_relative_to(venv)
    ):
        msg = f"{artifact.name}: installed CLI or package identity did not match {version}"
        raise ReleaseError(msg)


def _prepare_release(root: Path, out: Path, version: str, *, dry_run: bool) -> None:
    if (
        Path(
            os.fsdecode(_git(root, "rev-parse", "--show-toplevel").rstrip(b"\r\n"))
        ).resolve()
        != root
    ):
        msg = "run this script from a Snektest Git checkout"
        raise ReleaseError(msg)
    out = _fresh_output(out, root)
    with tempfile.TemporaryDirectory(
        prefix=".snektest-release-", dir=out.parent
    ) as temp:
        work = Path(temp)
        source = work / "source"
        source.mkdir()
        if dry_run:
            _copy_working_tree(root, source)
            print(
                f"Simulating {version} from the working tree (not a release).",
                flush=True,
            )
        else:
            head = _copy_head(root, source)
            print(f"Building {version} from HEAD {head}.", flush=True)
        notes = _prepare_versions(source, version, dry_run=dry_run)
        env = _stage_environment(work, root)
        if dry_run and _uv(source, env, "lock", "--check", check=False):
            _ = _uv(source, env, "lock")
        _ = _uv(source, env, "run", "--locked", "python", "scripts/release_check.py")
        artifacts = work / "artifacts"
        artifacts.mkdir()
        _ = _uv(
            source,
            env,
            "build",
            "--wheel",
            "--sdist",
            "--no-create-gitignore",
            "--out-dir",
            str(artifacts),
        )
        checksums = []
        for artifact in _verify_archives(artifacts, version):
            _verify_install(artifact, version, work / artifact.name, env)
            with artifact.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            checksums.append(f"{digest}  {artifact.name}\n")
        _ = (artifacts / "SHA256SUMS").write_text(
            "".join(checksums), encoding="ascii", newline="\n"
        )
        _ = (artifacts / "release-notes.md").write_text(
            notes, encoding="utf-8", newline="\n"
        )
        out.mkdir(mode=0o700)  # Never replace an existing path, even after the gate.
        for artifact in artifacts.iterdir():
            _ = artifact.rename(out / artifact.name)
    print(f"Verified local files: {out}")
    print(
        "Skipped: commits, review/merge, Git tags and pushes, hosted CI, upload and publication."
    )


def _stable_version(value: str) -> str:
    if not re.fullmatch(_STABLE, value):
        msg = "VERSION must be a stable MAJOR.MINOR.PATCH with no leading zeroes"
        raise argparse.ArgumentTypeError(msg)
    return value


def main(argv: Sequence[str] | None = None) -> int:
    """Run the local-only release preparation command."""
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    _ = mode.add_argument(
        "--dry-run",
        metavar="VERSION",
        type=_stable_version,
        help="simulate from the current working source",
    )
    _ = mode.add_argument(
        "--build",
        metavar="VERSION",
        type=_stable_version,
        help="build from a clean HEAD already prepared for VERSION",
    )
    _ = parser.add_argument(
        "--out",
        required=True,
        type=Path,
        help="new directory outside the checkout, with an existing parent",
    )
    args = parser.parse_args(argv)
    try:
        _prepare_release(
            _ROOT,
            args.out,
            args.dry_run or args.build,
            dry_run=args.dry_run is not None,
        )
    except (
        ReleaseError,
        OSError,
        subprocess.CalledProcessError,
        ValueError,
        tarfile.TarError,
        zipfile.BadZipFile,
    ) as error:
        print(f"release: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

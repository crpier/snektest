"""Local release preparation controls; never invoke the release gate here."""

lazy import io
lazy import json
lazy import os
lazy import shutil
lazy import subprocess
lazy import sys
lazy import tarfile
lazy import tempfile
lazy import zipfile
lazy from collections.abc import Generator
lazy from pathlib import Path
lazy from typing import cast

lazy from scripts.release import (
    ReleaseError,
    _copy_working_tree,
    _fresh_output,
    _prepare_versions,
    _verify_archives,
)
lazy from snektest import (
    assert_eq,
    assert_false,
    assert_in,
    assert_raises,
    cases,
    fixture,
    test,
)

_ROOT = Path(__file__).resolve().parents[2]
_SCRIPT = _ROOT / "scripts/release.py"
_TIMEOUT = 10


@fixture
def workspace() -> Generator[Path]:
    with tempfile.TemporaryDirectory() as directory:
        yield Path(directory).resolve()


def _git(root: Path, *args: str) -> None:
    _ = subprocess.run(["git", *args], cwd=root, check=True, timeout=_TIMEOUT)


def _write(root: Path, name: str, text: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    _ = path.write_text(text, encoding="utf-8")


def _cli(script: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", "-B", str(script), *args],
        cwd=script.parent.parent,
        check=False,
        capture_output=True,
        text=True,
        timeout=_TIMEOUT,
    )


@cases(mark="slow")
def test_invalid_cli_request(arguments: tuple[str, ...], diagnostic: str) -> None:
    out = workspace() / "release"
    result = _cli(_SCRIPT, *arguments, "--out", str(out))
    assert_eq(result.returncode, 2, msg=result.stderr)
    assert_in(diagnostic, result.stderr)
    assert_false(out.exists())


test_invalid_cli_request.case("no-mode", (), "one of the arguments")
test_invalid_cli_request.case(
    "two-modes", ("--dry-run", "1.2.3", "--build", "1.2.3"), "not allowed with"
)
test_invalid_cli_request.case(
    "dev", ("--dry-run", "1.2.3.dev0"), "stable MAJOR.MINOR.PATCH"
)
test_invalid_cli_request.case(
    "leading-zero", ("--build", "1.02.3"), "no leading zeroes"
)
test_invalid_cli_request.case(
    "path-like", ("--build", "../1.2.3"), "stable MAJOR.MINOR.PATCH"
)


@fixture
def checkout() -> Generator[Path]:
    root = workspace() / "checkout"
    root.mkdir()
    _git(root, "init", "--quiet")
    _write(root, ".gitignore", "dist/\n")
    _write(root, "snektest/_version.py", '__version__ = "1.2.3.dev4"\n')
    _write(root, "tests/isolated/test_public_api.py", '_VERSION = "1.2.3.dev4"\n')
    _write(
        root, "tests/meta/test_distribution_artifacts.py", '_VERSION = "1.2.3.dev4"\n'
    )
    _write(
        root,
        "CHANGELOG.md",
        "# Changelog\n\n## Unreleased\n\n- Fix a bug.\n\n## 1.2.2\n\n- Older.\n",
    )
    yield root


@test(mark="slow")
def test_simulation_uses_working_bytes_and_keeps_source_unchanged() -> None:
    root = checkout()
    _write(root, "tracked.txt", "index\n")
    _write(root, "deleted.txt", "index\n")
    _write(root, "nested/data.txt", "index\n")
    _git(root, "add", "--", "tracked.txt", "deleted.txt", "nested/data.txt")
    _write(root, "tracked.txt", "working tree\n")
    (root / "deleted.txt").unlink()
    _write(root, "new file.txt", "untracked\n")
    _write(root, "dist/old.whl", "ignored\n")
    _write(root, ".env.local", "sensitive filename\n")
    if os.name != "nt":
        (root / "link.txt").symlink_to("new file.txt")
        outside = root.parent / "outside"
        _write(outside, "data.txt", "outside the checkout\n")
        shutil.rmtree(root / "nested")
        (root / "nested").symlink_to(outside, target_is_directory=True)
    snapshot = root.parent / "snapshot"

    _copy_working_tree(root, snapshot)
    notes = _prepare_versions(snapshot, "1.2.3", dry_run=True)

    assert_eq((snapshot / "tracked.txt").read_text(), "working tree\n")
    assert_eq((snapshot / "new file.txt").read_text(), "untracked\n")
    for name in (".git", "dist", ".env.local", "link.txt", "deleted.txt"):
        assert_false((snapshot / name).exists(), msg=name)
    if os.name != "nt":
        assert_false((snapshot / "nested/data.txt").exists())
    assert_eq(
        (snapshot / "snektest/_version.py").read_text(), '__version__ = "1.2.3"\n'
    )
    assert_eq(
        (snapshot / "tests/isolated/test_public_api.py").read_text(),
        '_VERSION = "1.2.3"\n',
    )
    assert_eq(
        (snapshot / "tests/meta/test_distribution_artifacts.py").read_text(),
        '_VERSION = "1.2.3"\n',
    )
    assert_eq(notes, "## 1.2.3\n\n- Fix a bug.\n")
    assert_eq(_prepare_versions(snapshot, "1.2.3", dry_run=False), notes)
    assert_eq(
        (snapshot / "CHANGELOG.md").read_text(),
        f"# Changelog\n\n{notes}\n## 1.2.2\n\n- Older.\n",
    )
    assert_in("## Unreleased", (root / "CHANGELOG.md").read_text())
    assert_eq(
        (root / "snektest/_version.py").read_text(), '__version__ = "1.2.3.dev4"\n'
    )


@test(mark="slow")
def test_build_does_not_promote_development_version() -> None:
    root = checkout()

    with assert_raises(ReleaseError, match=r"expected 1\.2\.3 .*found 1\.2\.3\.dev4"):
        _ = _prepare_versions(root, "1.2.3", dry_run=False)

    assert_eq(
        (root / "snektest/_version.py").read_text(), '__version__ = "1.2.3.dev4"\n'
    )


@test(mark="slow")
def test_cli_rejects_mismatched_pin_before_running_the_gate() -> None:
    root = checkout()
    pin = "tests/meta/test_distribution_artifacts.py"
    _write(root, pin, '_VERSION = "1.2.3.dev3"\n')
    script = root / "scripts/release.py"
    script.parent.mkdir()
    _ = shutil.copyfile(_SCRIPT, script)
    out = root.parent / "result"

    result = _cli(script, "--dry-run", "1.2.3", "--out", str(out))

    assert_eq(result.returncode, 1, msg=result.stderr)
    assert_in(
        f"{pin}: expected version pin 1.2.3.dev4, found 1.2.3.dev3", result.stderr
    )
    assert_eq((root / pin).read_text(), '_VERSION = "1.2.3.dev3"\n')
    assert_false(out.exists())


@test(mark="slow")
def test_build_rejects_dirty_checkout() -> None:
    root = checkout()
    script = root / "scripts/release.py"
    script.parent.mkdir()
    _ = shutil.copyfile(_SCRIPT, script)
    out = root.parent / "result"

    result = _cli(script, "--build", "1.2.3", "--out", str(out))

    assert_eq(result.returncode, 1, msg=result.stderr)
    assert_in("--build requires a clean working tree and index", result.stderr)
    assert_false(out.exists())


@test(mark="medium")
def test_output_rejects_checkout_paths_and_existing_paths() -> None:
    work = workspace()
    root = work / "checkout"
    root.mkdir()
    occupied = work / "occupied"
    occupied.mkdir()
    _write(occupied, "keep.txt", "keep\n")
    unsafe = [root / "result", occupied]
    if os.name != "nt":
        alias = work / "alias"
        alias.symlink_to(root, target_is_directory=True)
        unsafe.append(alias / "result")
        dangling = work / "dangling"
        dangling.symlink_to(work / "missing")
        unsafe.append(dangling)

    for path in unsafe:
        with assert_raises(ReleaseError, match="fresh directory outside the checkout"):
            _ = _fresh_output(path, root)

    assert_eq((occupied / "keep.txt").read_text(), "keep\n")
    assert_false((root / "result").exists())
    assert_eq(_fresh_output(work / "fresh", root), work / "fresh")


@test(mark="slow")
def test_staging_environment_does_not_inherit_checkout_settings() -> None:
    work = workspace()
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            "import json, sys; from pathlib import Path; from scripts.release import _stage_environment; print(json.dumps(_stage_environment(Path(sys.argv[1]), Path.cwd())))",
            str(work),
        ],
        cwd=_ROOT,
        env={
            **os.environ,
            "UV_PROJECT_ENVIRONMENT": str(work / "do-not-touch"),
            "UV_CACHE_DIR": str(work / "ambient-cache"),
            "UV_PUBLISH_TOKEN": "placeholder",
            "TWINE_PASSWORD": "placeholder",
            "PYTHONPATH": str(_ROOT),
        },
        capture_output=True,
        text=True,
        check=True,
        timeout=_TIMEOUT,
    )
    staged = cast("dict[str, str]", json.loads(result.stdout))
    for name in (
        "UV_PROJECT_ENVIRONMENT",
        "UV_PUBLISH_TOKEN",
        "TWINE_PASSWORD",
        "PYTHONPATH",
    ):
        assert_false(name in staged, msg=name)
    assert_eq(Path(staged["UV_CACHE_DIR"]), work / "uv-cache")
    assert_eq(Path(staged["HOME"]), work / "home")
    assert_false((work / "ambient-cache").exists())


@test(mark="medium")
def test_artifact_names_alone_do_not_certify_the_version() -> None:
    out = workspace()
    wheel = out / "snektest-1.2.3-py3-none-any.whl"
    sdist = out / "snektest-1.2.3.tar.gz"
    metadata = b"Name: snektest\nVersion: 1.2.3\nRequires-Python: >=3.15\nLicense-Expression: MIT\n\n"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("snektest-1.2.3.dist-info/METADATA", metadata)
    member = tarfile.TarInfo("snektest-1.2.3/PKG-INFO")
    member.size = len(metadata)
    with tarfile.open(sdist, "w:gz") as archive:
        archive.addfile(member, io.BytesIO(metadata))
    assert_eq(_verify_archives(out, "1.2.3"), (wheel, sdist))

    with tarfile.open(sdist, "w:gz") as archive:
        archive.addfile(member, io.BytesIO(metadata.replace(b"1.2.3", b"1.2.4")))
    with assert_raises(ReleaseError, match=r"tar\.gz: expected Version: 1\.2\.3"):
        _ = _verify_archives(out, "1.2.3")

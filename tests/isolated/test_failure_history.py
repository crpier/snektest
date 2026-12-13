"""Storage tests for the CLI's private failure history."""

import json
import os
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

from snektest import (
    assert_eq,
    assert_false,
    assert_raises,
    assert_true,
    cases,
    skip,
    test,
)
from snektest._failure_history import _MAX_BYTES, History
from snektest.models import BadRequestError
from snektest.temporary import temporary_directory


@test(mark="slow")
def test_history_opens_in_user_cache_keyed_by_resolved_root() -> None:
    root = temporary_directory()
    project = root / "project"
    project.mkdir()
    start = project / "subdir"
    start.mkdir()
    cache = root / "user-cache"
    digest = sha256(os.fsencode(project.resolve())).hexdigest()
    expected = cache / "snektest" / "last-failed" / f"{digest}.json"
    script = """
from pathlib import Path
from snektest._failure_history import History

history = History.open(Path('..'))
print(history.path)
print(history.cwd)
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=start,
        env={**os.environ, "XDG_CACHE_HOME": str(cache)},
        capture_output=True,
        text=True,
        timeout=15,
        check=True,
    )
    assert_eq(result.stdout.splitlines(), [str(expected), str(start.resolve())])
    assert_false(cache.exists())


@test(mark="medium")
def test_history_round_trip_rebases_and_preserves_order() -> None:
    root = temporary_directory().resolve()
    selected = root / "test_example.py"
    selected.touch()
    cache_file = root / "user-cache" / "history.json"
    history = History(cache_file, root)
    case = "test_example.py::test_cases[é::case]"
    absolute_case = f"{selected}::test_cases[é::case]"
    plain = f"{selected}::test_example"

    with assert_raises(BadRequestError, match="No failure history found"):
        _ = history.load()
    assert_true(history.save((case, plain, case)))
    assert_eq(
        json.loads(cache_file.read_text(encoding="utf-8")),
        {"version": 1, "selectors": [absolute_case, plain, absolute_case]},
    )
    if os.name == "posix":
        assert_eq(cache_file.stat().st_mode & 0o777, 0o600)
    original_cwd = Path.cwd()
    try:
        os.chdir(root)
        filters = history.load()
    finally:
        os.chdir(original_cwd)
    assert_eq(
        [str(item) for item in filters], [case, "test_example.py::test_example", case]
    )
    assert_eq([item.exact for item in filters], [True, True, True])
    assert_true(history.save(()))
    assert_eq(history.load(), [])


@test(mark="medium")
def test_history_save_uses_initial_cwd_without_normalizing_symlink_parent() -> None:
    if os.name != "posix":
        skip("Native symlink/parent traversal on POSIX")
    root = temporary_directory().resolve()
    start = root / "start"
    start.mkdir()
    target = root / "target"
    target.mkdir()
    child = target / "child"
    child.mkdir()
    alias = start / "alias"
    try:
        alias.symlink_to(child, target_is_directory=True)
    except OSError as error:
        skip(f"Symlink creation unavailable: {error}")
    (target / "test_example.py").touch()
    (start / "test_example.py").touch()
    path = root / "history.json"
    history = History(path, start)
    # The body can change cwd before the CLI saves relative result selectors.
    assert_true(history.save(("alias/../test_example.py::test_case",)))
    original_cwd = Path.cwd()
    try:
        os.chdir(start)
        (selected,) = History(path, Path.cwd()).load()
        assert_eq(selected.file_path, Path("alias/../test_example.py"))
        assert_eq(selected.file_path.resolve(), (target / "test_example.py").resolve())
    finally:
        os.chdir(original_cwd)


@cases(mark="medium")
def test_history_rejects_malformed_documents(payload: bytes) -> None:
    root = temporary_directory()
    path = root / "history.json"
    _ = path.write_bytes(payload)
    with assert_raises(BadRequestError, match="without --failed or --no-cache"):
        _ = History(path, Path.cwd()).load()


test_history_rejects_malformed_documents.case("truncated", b'{"version":1')
test_history_rejects_malformed_documents.case(
    "version-bool", b'{"version":true,"selectors":[]}'
)
test_history_rejects_malformed_documents.case(
    "future-version", b'{"version":2,"selectors":[]}'
)
test_history_rejects_malformed_documents.case(
    "extra-key", b'{"version":1,"selectors":[],"metadata":{}}'
)
test_history_rejects_malformed_documents.case(
    "duplicate-key", b'{"version":2,"version":1,"selectors":[]}'
)
test_history_rejects_malformed_documents.case(
    "wrong-type", b'{"version":1,"selectors":[null]}'
)
test_history_rejects_malformed_documents.case(
    "relative", b'{"version":1,"selectors":["test_example.py::test_x"]}'
)


@cases(mark="medium")
def test_history_rejects_unusable_selectors(tail: str, *, state: str) -> None:
    root = temporary_directory()
    path = root / "history.json"
    selected = root / "test_example.py"
    if state == "dir":
        selected.mkdir()
    elif state == "file":
        selected.touch()
    selector = f"{selected}{tail}"
    _ = path.write_text(
        json.dumps({"version": 1, "selectors": [selector]}), encoding="utf-8"
    )
    with assert_raises(BadRequestError, match="without --failed or --no-cache"):
        _ = History(path, Path.cwd()).load()


test_history_rejects_unusable_selectors.case("bare-file", "", state="file")
test_history_rejects_unusable_selectors.case(
    "empty-case", "::test_value[]", state="file"
)
test_history_rejects_unusable_selectors.case(
    "malformed-case", "::test_value[left][right]", state="file"
)
test_history_rejects_unusable_selectors.case("directory", "::test_value", state="dir")
test_history_rejects_unusable_selectors.case(
    "missing-file", "::test_value", state="missing"
)


@test(mark="medium")
def test_oversized_history_invalidates_old_snapshot() -> None:
    root = temporary_directory()
    cache_file = root / "history.json"
    history = History(cache_file, Path.cwd())
    _ = cache_file.write_bytes(b" " * _MAX_BYTES + b'{"version":1,"selectors":[]}')
    with assert_raises(BadRequestError, match="Invalid or unreadable failure history"):
        _ = history.load()
    selected = root / "test_example.py"
    selected.touch()
    assert_true(history.save((f"{selected}::test_value",)))
    # Escaping non-ASCII case names pushes this snapshot over the byte limit.
    too_long = "é" * (_MAX_BYTES // 4)
    assert_false(history.save((f"{selected}::test_value[{too_long}]",)))
    with assert_raises(BadRequestError, match="No failure history found"):
        _ = history.load()


@test(mark="medium")
def test_history_write_failure_is_best_effort_and_cleans_up_temporary_file() -> None:
    root = temporary_directory()
    cache_file = root / "last-failed" / "history.json"
    cache_file.mkdir(parents=True)
    history = History(cache_file, Path.cwd())
    assert_false(history.save(()))
    assert_eq(list(cache_file.parent.iterdir()), [cache_file])
    with assert_raises(BadRequestError, match="Invalid or unreadable failure history"):
        _ = history.load()
    assert_false(History(None, None).save(()))

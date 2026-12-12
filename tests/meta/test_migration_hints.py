"""Retired Snektest imports have actionable collection hints."""

import subprocess
import sys
from pathlib import Path

from snektest import (
    assert_eq,
    assert_in,
    assert_not_in,
    assert_true,
    cases,
    temporary_directory,
)
from testutils.helpers import create_test_file, run_test_subprocess


def _collect(path: Path, *worker_args: str) -> str:
    completed = subprocess.run(
        [sys.executable, "-m", "snektest", *worker_args, str(path)],
        capture_output=True,
        check=False,
        text=True,
        timeout=20,
    )
    output = completed.stdout + completed.stderr
    assert_eq(completed.returncode, 2, msg=output)
    return output


@cases(mark="slow")
def test_removed_public_import_has_migration_hint(
    name: str, expected_hint: str, *worker_args: str
) -> None:
    path = create_test_file(temporary_directory(), f"from snektest import {name}\n")
    output = _collect(path, *worker_args)
    assert_in(path.name, output)
    assert_in(f"ImportError: cannot import name '{name}' from 'snektest'", output)
    hints = [line for line in output.splitlines() if line.startswith("Hint:")]
    assert_eq(len(hints), 1)
    assert_true(hints[0].startswith(expected_hint), msg=hints[0])

    result = run_test_subprocess(path, *worker_args, timeout=20)
    assert_eq(result["returncode"], 2)
    diagnostic = result["error"]["cause"]
    assert_eq(diagnostic["type"], "ImportError")
    assert_in(f"cannot import name '{name}' from 'snektest'", diagnostic["message"])
    assert_not_in(expected_hint, result["stdout"])


test_removed_public_import_has_migration_hint.case(
    "param",
    "Param",
    'Hint: use @cases and register each invocation with .case("id", ...).',
)
test_removed_public_import_has_migration_hint.case(
    "load-fixture-worker",
    "load_fixture",
    "Hint: call fixtures directly",
    "--workers",
    "1",
)
test_removed_public_import_has_migration_hint.case(
    "fixture", "Fixture", "Hint: call fixtures directly"
)
test_removed_public_import_has_migration_hint.case(
    "async-fixture", "AsyncFixture", "Hint: call fixtures directly"
)


@cases(mark="slow")
def test_unrelated_collection_errors_do_not_get_migration_hints(
    source: str, message: str
) -> None:
    path = create_test_file(temporary_directory(), source)
    output = _collect(path)
    assert_in(message, output)
    assert_not_in("Hint:", output)


test_unrelated_collection_errors_do_not_get_migration_hints.case(
    "other-package",
    "from pathlib import Param\n",
    "ImportError: cannot import name 'Param' from 'pathlib'",
)
test_unrelated_collection_errors_do_not_get_migration_hints.case(
    "other-snektest-import",
    "from snektest import missing_public_name\n",
    "ImportError: cannot import name 'missing_public_name' from 'snektest'",
)
test_unrelated_collection_errors_do_not_get_migration_hints.case(
    "lookalike-message",
    """raise ImportError("cannot import name 'Param' from 'snektest'", name="snektest")\n""",
    "ImportError: cannot import name 'Param' from 'snektest'",
)
test_unrelated_collection_errors_do_not_get_migration_hints.case(
    "unrelated-typeerror",
    "raise TypeError('Param.__init__() invalid application argument')\n",
    "TypeError: Param.__init__() invalid application argument",
)

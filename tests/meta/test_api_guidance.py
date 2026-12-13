"""The public examples are copyable and runnable as consumer tests."""

import subprocess
import sys
from pathlib import Path

from snektest import assert_eq, assert_in, temporary_directory, test
from testutils.helpers import create_test_file, run_test_subprocess


def _copy_example(directory: Path, example: str) -> Path:
    printed = subprocess.run(
        [sys.executable, "-m", "snektest", "--example", example],
        check=False,
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert_eq(printed.returncode, 0, msg=printed.stdout + printed.stderr)
    return create_test_file(directory, printed.stdout, name=f"test_{example}")


@test(mark="slow")
def test_printed_cases_example_has_runnable_named_rows() -> None:
    example = _copy_example(temporary_directory(), "parametrize")
    collection = run_test_subprocess(example, "--collect-only")
    assert_eq(collection["returncode"], 0, msg=collection["stdout"])
    names = [case["name"] for case in collection["tests"]]
    for case_name in ("test_price[small]", "test_cartesian_product[hello-world]"):
        selector = f"{example}::{case_name}"
        assert_in(selector, names)
        executed = run_test_subprocess(Path(selector))
        assert_eq(executed["returncode"], 0, msg=executed["stdout"])
        assert_eq(executed["passed"], 1)


@test(mark="slow")
def test_printed_cases_example_runs_rows_products_and_literals_in_order() -> None:
    example = _copy_example(temporary_directory(), "parametrize")
    collection = run_test_subprocess(example, "--collect-only")
    assert_eq(collection["returncode"], 0, msg=collection["stdout"])
    assert_eq(
        [case["name"].removeprefix(f"{example}::") for case in collection["tests"]],
        [
            "test_string_length[lowercase]",
            "test_string_length[uppercase]",
            "test_string_length[mixed]",
            "test_price[small]",
            "test_price[large]",
            "test_cartesian_product[hello-world]",
            "test_cartesian_product[hello-there]",
            "test_cartesian_product[hi-world]",
            "test_cartesian_product[hi-there]",
            "test_literal_backend[sqlite]",
            "test_literal_backend[mariadb]",
        ],
    )
    executed = run_test_subprocess(example)
    assert_eq(executed["returncode"], 0, msg=executed["stdout"])
    assert_eq(executed["passed"], 11)


@test(mark="slow")
def test_printed_fixture_example_calls_sync_and_async_fixtures() -> None:
    example = _copy_example(temporary_directory(), "fixtures")
    executed = run_test_subprocess(example)
    assert_eq(executed["returncode"], 0, msg=executed["stdout"])
    assert_eq(executed["passed"], 3)


@test(mark="slow")
def test_printed_transactions_example_runs_locally_and_in_workers() -> None:
    example = _copy_example(temporary_directory(), "transactions")
    collected = run_test_subprocess(example, "--collect-only", "--no-cache")
    assert_eq(collected["returncode"], 0, msg=collected["stdout"])
    assert_eq(
        [case["name"].removeprefix(f"{example}::") for case in collected["tests"]],
        ["test_share_transaction", "test_assertion_rolls_back"],
    )
    for workers in ((), ("--workers", "2")):
        executed = run_test_subprocess(example, "--no-cache", *workers)
        assert_eq(executed["returncode"], 0, msg=executed["stdout"])
        assert_eq(executed["passed"], 2)


@test(mark="slow")
def test_printed_basic_example_checks_rejection_and_recovery() -> None:
    example = _copy_example(temporary_directory(), "basic")
    selector = f"{example}::test_rejected_reservation_leaves_stock_available"
    collected = run_test_subprocess(Path(selector), "--collect-only", "--no-cache")
    assert_eq(collected["returncode"], 0, msg=collected["stdout"])
    assert_eq([row["name"] for row in collected["tests"]], [selector])

    executed = run_test_subprocess(Path(selector), "--no-cache")
    assert_eq(executed["returncode"], 0, msg=executed["stdout"])
    assert_eq(executed["passed"], 1)


@test(mark="slow")
def test_printed_basic_example_checks_original_exception_causes() -> None:
    example = _copy_example(temporary_directory(), "basic")
    executed = run_test_subprocess(Path(f"{example}::test_exception_cause"))
    assert_eq(executed["returncode"], 0, msg=executed["stdout"])
    assert_eq(executed["passed"], 1)


@test(mark="slow")
def test_printed_basic_example_binds_narrowed_values() -> None:
    example = _copy_example(temporary_directory(), "basic")
    executed = run_test_subprocess(Path(f"{example}::test_bound_narrowing_helpers"))
    assert_eq(executed["returncode"], 0, msg=executed["stdout"])
    assert_eq(executed["passed"], 1)

from __future__ import annotations

import json
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

from pydantic import TypeAdapter

from snektest import assert_eq, assert_in, assert_isinstance, assert_raises, cases, test
from snektest.annotations import PyFilePath
from snektest.cli import (
    CliOptions,
    ParseError,
    TestRunSummary,
    build_json_summary,
    parse_cli_args,
)
from snektest.collection import collect_tests_from_file
from snektest.models import FilterItem, PassedResult, TestName, TestResult
from snektest.utils import get_test_function_markers, get_test_function_mutex

MarkerDecorator = Callable[[Any], Any]


def _apply_markers(func: Callable[[], object | None], mark: Any) -> None:
    marker_decorator = cast("MarkerDecorator", test(mark=mark))
    marker_decorator(func)


@test()
def test_markers_are_stored_on_test_function() -> None:
    @test()
    def test_marked() -> None:
        pass

    _apply_markers(test_marked, "fast")
    assert_eq(get_test_function_markers(test_marked), ("fast",))


@test()
def test_markers_reject_invalid_value() -> None:
    def marked() -> None:
        pass

    with assert_raises(TypeError):
        _apply_markers(marked, ["fast", 123])
    with assert_raises(TypeError):
        _apply_markers(marked, "needs-s3")
    with assert_raises(TypeError):
        _apply_markers(marked, ("fast", "slow"))
    with assert_raises(TypeError):
        _apply_markers(marked, ["fast"])


@test()
def test_marker_normalization_inputs() -> None:
    @test(mark="medium")
    def test_marked() -> None:
        pass

    assert_eq(get_test_function_markers(test_marked), ("medium",))


@test()
def test_marker_literal_values() -> None:
    @test(mark="slow")
    def test_marked() -> None:
        pass

    assert_eq(get_test_function_markers(test_marked), ("slow",))


@test()
def test_mutex_is_stored_independently_from_markers() -> None:
    @test(mark="medium", mutex="database:bulk-user")
    def test_marked() -> None:
        pass

    assert_eq(get_test_function_markers(test_marked), ("medium",))
    assert_eq(get_test_function_mutex(test_marked), "database:bulk-user")


@test()
def test_mutex_rejects_empty_untrimmed_and_non_string_values() -> None:
    with assert_raises(TypeError):
        _ = test(mutex="")
    with assert_raises(TypeError):
        _ = test(mutex=" shared")
    with assert_raises(TypeError):
        _ = test(mutex=1)  # ty: ignore[invalid-argument-type]


@test
def test_cases_reject_invalid_mark() -> None:
    with assert_raises(TypeError, match="single Marker literal"):
        _ = cases(mark="needs-s3")  # ty: ignore[invalid-argument-type]
    with assert_raises(TypeError, match="single Marker literal"):
        _ = cases(mark=("fast", "slow"))  # ty: ignore[invalid-argument-type]


@test
def test_cases_reject_invalid_mutex() -> None:
    for mutex in ("", " shared"):
        with assert_raises(TypeError, match="Mutex must be"):
            _ = cases(mutex=mutex)
    with assert_raises(TypeError, match="Mutex must be"):
        _ = cases(mutex=1)  # ty: ignore[invalid-argument-type]


@test
def test_cases_reject_invalid_xfail() -> None:
    for reason in ("", " known defect"):
        with assert_raises(TypeError, match="Outcome reason must be"):
            _ = cases(xfail=reason)
    with assert_raises(TypeError, match="Outcome reason must be"):
        _ = cases(xfail=1)  # ty: ignore[invalid-argument-type]


@test()
def test_collect_tests_from_file_filters_on_marker() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        test_file = Path(tmp) / "test_collection_markers.py"
        _ = test_file.write_text(
            """
from snektest import test

@test(mark="fast")
def test_fast() -> None:
    pass

@test()
def test_unmarked() -> None:
    pass
""".lstrip()
        )

        file_path = TypeAdapter(PyFilePath).validate_python(test_file)
        filter_item = FilterItem(str(test_file))

        fast = collect_tests_from_file(file_path, filter_item, mark="fast")
        medium = collect_tests_from_file(file_path, filter_item, mark="medium")

        assert_eq(fast.cases[0].name.func_name, "test_fast")
        assert_eq(fast.cases[0].markers, ("fast",))
        assert_eq(medium.cases, ())


@test()
def test_parse_cli_args_mark_option() -> None:
    options = parse_cli_args(["--mark", "fast", "."])
    options = assert_isinstance(options, CliOptions)

    assert_eq(options.mark, "fast")


@test()
def test_parse_cli_args_mark_missing_value() -> None:
    result = parse_cli_args(["--mark"])
    result = assert_isinstance(result, ParseError)
    assert_in("Missing value for --mark", result.message)


@test()
def test_parse_cli_args_mark_only_once() -> None:
    result = parse_cli_args(["--mark", "fast", "--mark", "slow"])
    result = assert_isinstance(result, ParseError)
    assert_in("Only one --mark value", result.message)


@test()
def test_parse_cli_args_mark_rejects_option_value() -> None:
    result = parse_cli_args(["--mark", "--pdb"])
    result = assert_isinstance(result, ParseError)
    assert_in("Missing value for --mark", result.message)


@test()
def test_parse_cli_args_mark_rejects_unknown_marker() -> None:
    result = parse_cli_args(["--mark", "needs-s3"])
    result = assert_isinstance(result, ParseError)
    assert_in("Invalid --mark value", result.message)


@test()
def test_json_output_includes_markers() -> None:
    test_result = TestResult(
        name=TestName(
            file_path=Path("tests/test_fake.py"), func_name="test_x", params_part=""
        ),
        duration=0.5,
        result=PassedResult(),
        markers=("fast",),
        captured_output="",
        fixture_teardown_failures=(),
        fixture_teardown_output=None,
        warnings=(),
    )
    summary = TestRunSummary(
        total_tests=1,
        passed=1,
        skipped=0,
        expected_failures=0,
        unexpected_passes=0,
        failed=0,
        errors=0,
        fixture_teardown_failed=0,
        run_teardown_failed=0,
        session_teardown_failed=0,
        run_teardown_failures=[],
        test_results=[test_result],
        session_teardown_failures=[],
    )
    output = json.dumps(build_json_summary(summary))
    parsed = json.loads(output)
    assert_eq(parsed["tests"][0]["markers"], ["fast"])
    assert_eq(parsed["tests"][0]["status"], "passed")

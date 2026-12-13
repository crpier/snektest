"""Exercise replay selection through the real local and spawned runners."""

from textwrap import dedent

from snektest import (
    assert_eq,
    assert_false,
    assert_raises,
    cases,
    temporary_directory,
    test,
)
from snektest.models import ArgsError, CollectionError, FilterItem
from snektest.runner import run_tests_programmatic


@test(mark="medium")
def test_exact_selector_rejects_file_only_directory_and_missing_paths() -> None:
    root = temporary_directory()
    suite = root / "test_replay.py"
    suite.touch()
    with assert_raises(ArgsError, match="expected a file and test name"):
        _ = FilterItem(str(suite), exact=True)
    with assert_raises(ArgsError, match="expected a file and test name"):
        _ = FilterItem(f"{root}::test_replay", exact=True)
    with assert_raises(ArgsError, match="path does not exist"):
        _ = FilterItem(f"{root / 'test_missing.py'}::test_replay", exact=True)


@cases(mark="slow")
async def test_stale_plain_selector_does_not_expand_into_case_table(
    workers: int | None,
) -> None:
    root = temporary_directory()
    ran = root / "body-ran"
    suite = root / "test_replay.py"
    _ = suite.write_text(
        dedent(f"""
            from pathlib import Path

            from snektest import cases, test

            @test(mark="fast")
            def test_kept() -> None:
                _ = Path({str(ran)!r}).touch()

            @cases(mark="medium")
            def test_changed(value: int) -> None:
                _ = Path({str(ran)!r}).touch()

            test_changed.case("new-case", 1)
        """),
        encoding="utf-8",
    )
    with assert_raises(CollectionError, match="now parameterized"):
        _ = await run_tests_programmatic(
            [
                FilterItem(f"{suite}::test_kept", exact=True),
                FilterItem(f"{suite}::test_changed", exact=True),
            ],
            workers=workers,
            allow_empty=True,
            mark="fast",
            keyword="kept",
        )
    assert_false(ran.exists())


test_stale_plain_selector_does_not_expand_into_case_table.case("local", None)
test_stale_plain_selector_does_not_expand_into_case_table.case("spawn", 1)


@cases(mark="slow")
async def test_exact_selectors_narrow_globally_without_losing_repeats(
    workers: int | None,
) -> None:
    suite = temporary_directory() / "test_replay.py"
    _ = suite.write_text(
        dedent("""
            from snektest import assert_true, cases, test

            @test(mark="medium")
            def test_excluded() -> None:
                raise RuntimeError("excluded body ran")

            @cases(mark="fast")
            def test_table(should_run: bool) -> None:
                assert_true(should_run)

            test_table.case("selected", True)
            test_table.case("not-selected", False)

            @test(mark="fast")
            def test_plain() -> None:
                pass
        """),
        encoding="utf-8",
    )
    row = f"{suite}::test_table[selected]"
    plain = f"{suite}::test_plain"
    result = await run_tests_programmatic(
        [
            FilterItem(selector, exact=True)
            for selector in (f"{suite}::test_excluded", row, plain, row)
        ],
        mark="fast",
        workers=workers,
    )
    assert_eq(result.passed, 3)
    assert_eq(
        tuple(test_result.selector for test_result in result.test_results),
        (row, plain, row),
    )


test_exact_selectors_narrow_globally_without_losing_repeats.case("local", None)
test_exact_selectors_narrow_globally_without_losing_repeats.case("spawn", 1)

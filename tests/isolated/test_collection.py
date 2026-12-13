"""Tests for test-module discovery and collection."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path
lazy import os

from pydantic import TypeAdapter

from snektest import assert_eq, assert_in, assert_raises, test
from snektest.annotations import PyFilePath
from snektest.collection import (
    collect_tests_from_file,
    collect_tests_from_filters,
    generate_file_list,
)
from snektest.models import CollectionError, FilterItem


@test(mark="slow")
def test_generate_file_list_excludes_gitignored_files() -> None:
    """Recursive discovery leaves ignored generated tests out of a run."""
    with tempfile.TemporaryDirectory() as tmp:
        repository = Path(tmp)
        _ = subprocess.run(
            ["git", "init", "--quiet", str(repository)],
            check=True,
            capture_output=True,
        )
        _ = (repository / ".gitignore").write_text("ignored/\n")
        _ = (repository / "test_included.py").write_text("")
        ignored_directory = repository / "ignored"
        ignored_directory.mkdir()
        _ = (ignored_directory / "test_generated.py").write_text("")

        file_paths = generate_file_list(FilterItem(str(repository)))

    assert_eq([path.name for path in file_paths], ["test_included.py"])


@test()
def test_generate_file_list_sorts_directory_candidates() -> None:
    """Filesystem enumeration order does not affect the canonical plan."""
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        _ = (directory / "test_z.py").write_text("")
        _ = (directory / "test_a.py").write_text("")

        file_paths = generate_file_list(FilterItem(str(directory)))

    assert_eq([path.name for path in file_paths], ["test_a.py", "test_z.py"])


@test()
def test_collection_uses_definition_order_and_assigns_ordinals() -> None:
    """Cases retain source order rather than alphabetical member order."""
    with tempfile.TemporaryDirectory() as tmp:
        test_file = Path(tmp) / "test_definition_order.py"
        _ = test_file.write_text(
            """
from snektest import test

@test()
def test_z() -> None:
    pass

@test()
def test_a() -> None:
    pass
""".lstrip()
        )

        test_cases = collect_tests_from_filters([FilterItem(str(test_file))])

    assert_eq([case.name.func_name for case in test_cases], ["test_z", "test_a"])
    assert_eq([case.ordinal for case in test_cases], [0, 1])


@test()
def test_collection_preserves_repeated_filter_occurrences() -> None:
    """Selecting the same case twice produces two distinct plan ordinals."""
    with tempfile.TemporaryDirectory() as tmp:
        test_file = Path(tmp) / "test_repeated_filter.py"
        _ = test_file.write_text(
            """
from snektest import test

@test()
def test_one() -> None:
    pass
""".lstrip()
        )
        selected_filter = FilterItem(str(test_file))

        test_cases = collect_tests_from_filters([selected_filter, selected_filter])

    assert_eq([str(case.name) for case in test_cases], [str(test_cases[0].name)] * 2)
    assert_eq([case.ordinal for case in test_cases], [0, 1])


@test()
def test_collection_rejects_duplicate_case_identity_within_selection() -> None:
    """Two discovered callables cannot silently claim one case identity."""
    with tempfile.TemporaryDirectory() as tmp:
        test_file = Path(tmp) / "test_duplicate_identity.py"
        _ = test_file.write_text(
            """
from snektest import test

@test()
def first() -> None:
    pass

first.__name__ = "test_same"

@test()
def second() -> None:
    pass

second.__name__ = "test_same"
""".lstrip()
        )

        with assert_raises(CollectionError):
            _ = collect_tests_from_filters([FilterItem(str(test_file))])


@test(mark="medium")
def test_repeated_named_collection_preserves_candidates_and_discovery_paths() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        test_file = root / "test_named.py"
        (root / "nested").mkdir()
        discovery_alias = root / "nested" / ".." / test_file.name
        source = """
from snektest import cases

@cases(mark="fast", mutex="first")
def test_row(value: int) -> None:
    pass

test_row.case("z", 42)
first = test_row

@cases(mark="fast", xfail="known problem")
def test_row(*, expected: int) -> None:
    pass

test_row.case("a", expected=7)
second = test_row
del test_row
""".lstrip()
        _ = test_file.write_text(source, encoding="utf-8")
        selected = FilterItem(f"{discovery_alias}::test_row[a]", exact=True)
        plan = collect_tests_from_filters(
            [selected, FilterItem(f"{test_file}::test_row"), selected], mark="fast"
        )

        assert_eq(
            [str(case.name) for case in plan],
            [
                str(selected),
                f"{test_file}::test_row[z]",
                f"{test_file}::test_row[a]",
                str(selected),
            ],
        )
        assert_eq([case.ordinal for case in plan], [0, 1, 2, 3])
        assert_eq(
            [case.name.resolved_file_path for case in plan], [test_file.resolve()] * 4
        )
        z_line = source.splitlines().index('test_row.case("z", 42)') + 1
        a_line = source.splitlines().index('test_row.case("a", expected=7)') + 1
        assert_eq(
            [case.name.registration_line for case in plan],
            [a_line, z_line, a_line, a_line],
        )
        assert_eq([case.param_values for case in plan], [(), (42,), (), ()])
        assert_eq(
            [case.param_kwargs for case in plan],
            [{"expected": 7}, None, {"expected": 7}, {"expected": 7}],
        )
        assert_eq([case.mutex for case in plan], [None, "first", None, None])
        assert_eq(plan[2].expected_failure_reason, "known problem")


@test(mark="medium")
def test_repeated_named_collection_rejects_duplicate_aliases() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        test_file = Path(tmp) / "test_duplicate_alias.py"
        _ = test_file.write_text(
            """
from snektest import test

@test
def test_first() -> None:
    pass

@test
def test_target() -> None:
    pass

alias = test_target
""".lstrip(),
            encoding="utf-8",
        )
        first = FilterItem(f"{test_file}::test_first")
        target = FilterItem(f"{test_file}::test_target", exact=True)
        with assert_raises(CollectionError, match="Collected duplicate test case"):
            _ = collect_tests_from_filters([first, target])


@test(mark="medium")
def test_named_collection_observes_changes_from_another_module_import() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        package = Path(tmp) / "pkg"
        package.mkdir()
        _ = (package / "__init__.py").write_text("", encoding="utf-8")
        subject = package / "test_subject.py"
        _ = subject.write_text(
            "from snektest import test\n\n@test\ndef test_before(): pass\n",
            encoding="utf-8",
        )
        mutator = package / "test_mutator.py"
        _ = mutator.write_text(
            """
from snektest import test

from . import test_subject

test_subject.test_before.__name__ = "test_after"

@test
def test_mutator() -> None:
    pass
""".lstrip(),
            encoding="utf-8",
        )
        before = FilterItem(f"{subject}::test_before")
        plan = collect_tests_from_filters(
            [
                before,
                before,
                FilterItem(str(mutator)),
                FilterItem(f"{subject}::test_after"),
            ]
        )

    assert_eq(
        [case.name.func_name for case in plan],
        ["test_before", "test_before", "test_mutator", "test_after"],
    )
    assert_eq(plan[0].function, plan[-1].function)


@test(mark="medium")
def test_relative_collection_uses_the_current_directory_or_explicit_root() -> None:
    original_cwd = Path.cwd()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        later = root / "later"
        later.mkdir()
        filename = Path("test_value.py")
        for directory, name in ((root, "before"), (later, "after")):
            _ = (directory / filename).write_text(
                f"from snektest import test\n\n@test\ndef test_{name}(): pass\n",
                encoding="utf-8",
            )
        trigger = root / "test_move.py"
        _ = trigger.write_text(
            f"import os\nfrom snektest import test\n\nos.chdir({str(later)!r})\n"
            "\n@test\ndef test_move(): pass\n",
            encoding="utf-8",
        )
        try:
            os.chdir(root)
            before = FilterItem(f"{filename}::test_before")
            plan = collect_tests_from_filters(
                [
                    before,
                    FilterItem(str(trigger)),
                    FilterItem(f"{filename}::test_after"),
                ]
            )
            explicit = collect_tests_from_file(filename, before, collection_root=root)
        finally:
            os.chdir(original_cwd)

        assert_eq(
            [case.name.resolved_file_path for case in plan],
            [
                (root / filename).resolve(),
                trigger.resolve(),
                (later / filename).resolve(),
            ],
        )
        assert_eq([case.name.func_name for case in explicit.cases], ["test_before"])


@test()
def test_collection_rejects_empty_plan() -> None:
    """A successful command cannot silently report a zero-test run."""
    with tempfile.TemporaryDirectory() as tmp, assert_raises(CollectionError):
        _ = collect_tests_from_filters([FilterItem(tmp)])


@test()
def test_collection_rejects_run_fixture_identity_collision() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        test_file = Path(tmp) / "test_run_collision.py"
        _ = test_file.write_text(
            """
from collections.abc import Generator

from snektest import fixture, test

@fixture(scope="run")
def descriptor() -> Generator[str]:
    yield "first"

first_descriptor = descriptor

@fixture(scope="run")
def descriptor() -> Generator[str]:
    yield "second"

@test()
def test_one() -> None:
    pass
""".lstrip()
        )

        with assert_raises(CollectionError) as raised:
            _ = collect_tests_from_filters([FilterItem(str(test_file))])

    assert_in("Run fixture identity collision", str(raised.exception))


@test()
def test_collect_tests_from_file_reimports_in_a_new_session() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        test_file = tmp_dir / "test_collection_generated.py"
        event_file = tmp_dir / "import-events"
        _ = test_file.write_text(
            f"""
from pathlib import Path

from snektest import test

with Path({str(event_file)!r}).open("a") as events:
    _ = events.write("imported\\n")

@test()
def test_one() -> None:
    pass
""".lstrip()
        )

        file_path = TypeAdapter(PyFilePath).validate_python(test_file)
        filter_item = FilterItem(str(test_file))

        first = collect_tests_from_file(file_path, filter_item)
        second = collect_tests_from_file(file_path, filter_item)

        assert_eq(len(first.cases), 1)
        assert_eq(len(second.cases), 1)
        assert_eq(event_file.read_text().splitlines(), ["imported", "imported"])


@test()
def test_collect_tests_from_file_filters_function_and_params() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        test_file = Path(tmp) / "test_collection_generated_params.py"
        _ = test_file.write_text(
            """
from snektest import cases, test

@cases
def test_param(x: int) -> None:
    _ = x

test_param.case("one", 1)

@test()
def test_other() -> None:
    pass
""".lstrip()
        )

        file_path = TypeAdapter(PyFilePath).validate_python(test_file)
        selected = collect_tests_from_file(
            file_path,
            FilterItem(f"{test_file}::test_other"),
        )
        parametrized = collect_tests_from_file(
            file_path,
            FilterItem(f"{test_file}::test_param[one]"),
        )
        unmatched = collect_tests_from_file(
            file_path,
            FilterItem(f"{test_file}::test_param[does not match]"),
        )

        assert_eq(selected.cases[0].name.func_name, "test_other")
        assert_eq(parametrized.cases[0].name.params_part, "one")
        assert_eq(parametrized.cases[0].param_values, (1,))
        assert_eq(unmatched.cases, ())


@test()
def test_collect_tests_from_file_spec_loader_failure_raises_collection_error() -> None:
    def fake_spec(_name: object, _path: object) -> None:
        return None

    with assert_raises(CollectionError):
        _ = collect_tests_from_file(
            TypeAdapter(PyFilePath).validate_python(Path(__file__)),
            FilterItem(str(Path(__file__))),
            spec_loader=fake_spec,
        )

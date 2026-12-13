"""Opt-in console navigation for the canonical collection plan."""

lazy from collections.abc import Sequence
lazy from pathlib import Path

lazy from snektest._fixture_references import FixtureReferences
lazy from snektest._source_location import declaration_line, resolve_source_path
lazy from snektest.models import TestCase, TestFunction


def _escape(text: str) -> str:
    # Use the builtin string even if a decorator accepted a str subclass.
    return "".join(
        char if char.isprintable() else char.encode("unicode_escape").decode("ascii")
        for char in str.__str__(text)
    )


def _location(path: Path | None, line: int | None, cwd: Path | None) -> str | None:
    if path is None or line is None or line < 1 or not path.is_absolute():
        return None
    if cwd is not None and path.is_relative_to(cwd):
        path = path.relative_to(cwd)
    return f"{_escape(str(path))}:{line}"


def _print_labels(case: TestCase) -> None:
    labels: list[str] = []
    if case.markers:
        labels.append("mark=" + ",".join(map(_escape, case.markers)))
    if case.mutex is not None:
        labels.append(f"mutex={_escape(case.mutex)}")
    if case.expected_failure_reason is not None:
        labels.append("xfail")
    if labels:
        print("  " + "  ".join(labels))


def _print_fixture_references(
    references: FixtureReferences,
    function: TestFunction,
    cwd: Path | None,
    source_paths: dict[str, Path | None],
) -> None:
    hints: list[str] = []
    for reference in references.for_test(function):
        if not reference.path.is_absolute():
            continue  # The fixture's original compilation directory is unknown.
        path = resolve_source_path(str(reference.path), source_paths)
        location = _location(path, reference.line, cwd)
        if location is None:
            continue
        via = f"  via {_escape(reference.via)}" if reference.via is not None else ""
        hints.append(
            f"    {_escape(reference.name)} ({_escape(reference.scope)})  {location}{via}"
        )
    if hints:
        print("  Fixture references (static):")
        for hint in hints:
            print(hint)


def print_collection_listing(cases: Sequence[TestCase], *, cwd: Path | None) -> None:
    """Print every original selector and optional, non-selector metadata."""
    references = FixtureReferences()
    source_paths: dict[str, Path | None] = {}
    previous: TestFunction | None = None
    for case in cases:
        print(case.name)
        path = case.name.resolved_file_path
        new_declaration = case.function is not previous
        if new_declaration and path is not None:
            line = declaration_line(case.function, path, source_paths)
            test_site = _location(path, line, cwd)
            if test_site is not None:
                print(f"  Test: {test_site}")
        case_site = _location(path, case.name.registration_line, cwd)
        if case_site is not None:
            print(f"  Case: {case_site}")
        _print_labels(case)
        if new_declaration:
            _print_fixture_references(references, case.function, cwd, source_paths)
        previous = case.function

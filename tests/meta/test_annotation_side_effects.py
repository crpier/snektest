"""Binding real Python 3.15 declarations must not run annotation expressions."""

lazy import json
lazy import subprocess
lazy import sys
lazy from pathlib import Path
lazy from textwrap import dedent
lazy from typing import Any, cast

lazy from snektest import (
    assert_eq,
    assert_false,
    assert_in,
    cases,
    temporary_directory,
    test,
)

_MODES = ((), ("--workers", "1"))
# No future import: exercise Python 3.15's native deferred annotations.
_PROBE = dedent("""
    from pathlib import Path
    from typing import Annotated

    from snektest import assert_eq, cases, fixture, test

    def record_annotation() -> str:
        Path("annotation-ran").touch()
        return "metadata"
""")
_FORWARDER = dedent("""
    from functools import wraps

    def forward(function):
        @wraps(function)
        def wrapper(*args, **kwargs):
            return function(*args, **kwargs)
        return wrapper
""")


def _write_consumer(source: str) -> Path:
    path = temporary_directory() / "test_consumer.py"
    _ = path.write_text(_PROBE + dedent(source), encoding="utf-8")
    return path


def _run(path: Path, *args: str, exit_code: int) -> dict[str, Any]:
    result = subprocess.run(
        [
            sys.executable,
            "-X",
            f"lazy_imports={sys.get_lazy_imports()}",
            "-m",
            "snektest",
            "--json-output",
            *args,
        ],
        cwd=path.parent,
        capture_output=True,
        encoding="utf-8",
        check=False,
        timeout=30,
    )
    assert_false(
        (path.parent / "annotation-ran").exists(),
        msg=f"Annotation expression ran for {args!r}:\n{result.stdout}{result.stderr}",
    )
    assert_eq(result.returncode, exit_code, msg=result.stdout + result.stderr)
    return cast("dict[str, Any]", json.loads(result.stdout))


def _collect(path: Path, selector: str) -> None:
    document = _run(path, "--collect-only", selector, exit_code=0)
    assert_eq(document["kind"], "collection")
    assert_eq([entry["name"] for entry in document["tests"]], [selector])


@cases(mark="slow")
def test_declarations_leave_annotations_lazy(source: str, *, name: str) -> None:
    path = _write_consumer(source)
    selector = f"{path.name}::{name}"
    _collect(path, selector)
    for mode in _MODES:
        completed = _run(path, *mode, selector, exit_code=0)
        assert_eq(completed["kind"], "test_run")
        assert_eq(
            [(entry["name"], entry["status"]) for entry in completed["tests"]],
            [(selector, "passed")],
        )


test_declarations_leave_annotations_lazy.case(
    "test",
    """
    @test
    def test_default(value: int = 3) -> Annotated[None, record_annotation()]:
        assert_eq(value, 3)
    """,
    name="test_default",
)
test_declarations_leave_annotations_lazy.case(
    "wrapped-cases",
    _FORWARDER
    + dedent("""
        @cases
        @forward
        def test_row(value: Annotated[int, record_annotation()], /, *, expected: int) -> None:
            assert_eq(value, expected)

        test_row.case("row", 7, expected=7)
    """),
    name="test_row[row]",
)
test_declarations_leave_annotations_lazy.case(
    "session-fixture",
    """
    from collections.abc import AsyncGenerator

    @fixture(scope="session")
    async def resource() -> Annotated[AsyncGenerator[int], record_annotation()]:
        yield 11

    @test
    async def test_resource() -> None:
        assert_eq(await resource(), 11)
    """,
    name="test_resource",
)
test_declarations_leave_annotations_lazy.case(
    "run-fixture",
    """
    from collections.abc import Generator

    @fixture(scope="run")
    def descriptor() -> Annotated[Generator[int], record_annotation()]:
        yield 13

    @test
    def test_descriptor() -> None:
        assert_eq(descriptor(), 13)
    """,
    name="test_descriptor",
)


@cases(mark="slow")
def test_invalid_declarations_leave_annotations_lazy(
    source: str, *, message_parts: tuple[str, ...]
) -> None:
    path = _write_consumer(source)
    for mode in (("--collect-only",), *_MODES):
        rejected = _run(path, *mode, path.name, exit_code=2)
        assert_eq(rejected["kind"], "error")
        assert_eq(rejected["error"]["category"], "collection")
        for part in message_parts:
            assert_in(part, rejected["error"]["message"])


test_invalid_declarations_leave_annotations_lazy.case(
    "wrapped-test",
    _FORWARDER
    + dedent("""
        @test
        @forward
        def test_required(value: Annotated[int, record_annotation()], /) -> None:
            raise RuntimeError("invalid test body ran")
    """),
    message_parts=("must be callable without arguments", "'value'"),
)
test_invalid_declarations_leave_annotations_lazy.case(
    "wrapped-cases",
    _FORWARDER
    + dedent("""
        @cases
        @forward
        def test_row(value: int, /, *, expected: Annotated[int, record_annotation()]) -> None:
            raise RuntimeError("invalid case body ran")

        test_row.case("missing-keyword", 7)
    """),
    message_parts=("does not match the test signature", "'expected'"),
)
test_invalid_declarations_leave_annotations_lazy.case(
    "run-fixture",
    """
    from collections.abc import Generator

    @fixture(scope="run")
    def descriptor(value: Annotated[int, record_annotation()] = 13) -> Generator[int]:
        yield value
    """,
    message_parts=("Run fixtures cannot accept parameters",),
)


@test(mark="slow")
def test_invalid_session_fixture_leaves_annotations_lazy_at_load() -> None:
    path = _write_consumer("""
        from collections.abc import Generator

        @fixture(scope="session")
        def resource(value: Annotated[int, record_annotation()] = 11) -> Generator[int]:
            yield value

        @test
        def test_resource() -> None:
            _ = resource()
    """)
    selector = f"{path.name}::test_resource"
    _collect(path, selector)
    for mode in _MODES:
        rejected = _run(path, *mode, selector, exit_code=1)
        assert_eq(rejected["kind"], "test_run")
        assert_eq(
            [(entry["name"], entry["status"]) for entry in rejected["tests"]],
            [(selector, "error")],
        )
        error = rejected["tests"][0]["exception"]
        assert_eq(error["type"], "FixtureError")
        assert_in(
            "Session fixture resource cannot accept parameters: value", error["message"]
        )

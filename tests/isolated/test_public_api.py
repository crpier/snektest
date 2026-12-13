"""Compatibility tests for snektest's deliberate top-level interface."""

from __future__ import annotations

import ast
import asyncio
from collections.abc import AsyncGenerator, Generator
from contextvars import Context
from pathlib import Path
from typing import cast

import snektest
from snektest import (
    FixtureError,
    assert_eq,
    assert_false,
    assert_isinstance,
    assert_raises,
    assert_true,
    fixture,
    test,
)

_DEVELOPMENT_VERSION = "0.17.0.dev0"

_PUBLIC_ERRORS = {
    "AssertionFailure",
    "BadRequestError",
    "CollectionError",
    "FixtureError",
    "SchemaGenerationError",
    "SnektestError",
    "TestTimeoutError",
}


def _stub_exports() -> list[str]:
    stub_path = Path(snektest.__file__).with_name("__init__.pyi")
    module = ast.parse(stub_path.read_text())
    for statement in module.body:
        if not isinstance(statement, ast.Assign):
            continue
        if any(
            isinstance(target, ast.Name) and target.id == "__all__"
            for target in statement.targets
        ):
            return cast("list[str]", ast.literal_eval(statement.value))
    msg = "snektest/__init__.pyi does not declare __all__"
    raise RuntimeError(msg)


@test(mark="fast")
def test_package_exposes_development_version() -> None:
    assert_eq(snektest.__version__, _DEVELOPMENT_VERSION)
    assert_true("__version__" in snektest.__all__)


@test(mark="fast")
def test_runtime_and_stub_exports_match() -> None:
    """The installed runtime and static interface advertise the same names."""
    assert_eq(snektest.__all__, _stub_exports())
    assert_true(set(snektest.__all__) >= _PUBLIC_ERRORS)


@test(mark="fast")
def test_public_errors_share_conventional_hierarchy() -> None:
    """User-facing framework errors are catchable conventionally and together."""
    base = assert_isinstance(snektest.SnektestError, type)
    for error_name in sorted(_PUBLIC_ERRORS - {"SnektestError"}):
        error_type = assert_isinstance(getattr(snektest, error_name), type)
        assert_true(issubclass(error_type, Exception))
        assert_true(issubclass(error_type, base))

    assertion_failure = assert_isinstance(snektest.AssertionFailure, type)
    assert_true(issubclass(assertion_failure, AssertionError))


@test(mark="fast")
def test_fixture_calls_require_an_active_registry() -> None:
    """A decorated generator does not acquire a standalone lifetime."""

    @fixture
    def scoped_value() -> Generator[int]:
        yield 1

    with assert_raises(FixtureError):
        _ = Context().run(scoped_value)


@test(mark="fast")
async def test_async_fixture_calls_require_an_active_registry() -> None:
    """Calling and awaiting a fixture both require the owning lifetime."""

    @fixture
    async def scoped_value() -> AsyncGenerator[int]:
        yield 1

    with assert_raises(FixtureError):
        _ = Context().run(scoped_value)

    task = Context().run(asyncio.create_task, scoped_value())
    with assert_raises(FixtureError):
        _ = await task


@test(mark="fast")
def test_retired_fixture_and_parameter_types_are_not_public() -> None:
    for name in ("Param", "Fixture", "AsyncFixture", "load_fixture"):
        assert_false(hasattr(snektest, name))
        assert_false(name in snektest.__all__)
    assert_true("cases" in snektest.__all__)


@test(mark="fast")
def test_internal_invariant_error_is_not_public() -> None:
    """Internal control-flow failures are not part of the supported interface."""
    assert_false(hasattr(snektest, "UnreachableError"))
    assert_false("UnreachableError" in snektest.__all__)

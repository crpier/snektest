"""Compatibility tests for the public interface shipped in the wheel."""

from __future__ import annotations

import email.parser
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path
from textwrap import dedent

from snektest import assert_eq, assert_in, assert_true, test
from testutils.fixtures import tmp_dir_fixture

_TIMEOUT_SECONDS = 60


def _run(command: list[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
    environment = dict(os.environ)
    environment.pop("COVERAGE_PROCESS_START", None)
    return subprocess.run(
        command,
        cwd=cwd,
        capture_output=True,
        check=False,
        env=environment,
        text=True,
        timeout=_TIMEOUT_SECONDS,
    )


def _wheel_members(wheel: Path) -> list[str]:
    with zipfile.ZipFile(wheel) as archive:
        members = archive.namelist()
        metadata_path = next(
            name for name in members if name.endswith(".dist-info/METADATA")
        )
        metadata = email.parser.BytesParser().parsebytes(archive.read(metadata_path))
    assert_in("typing", metadata.get_all("Provides-Extra", []))
    return members


@test(mark="slow")
def test_built_wheel_exposes_runtime_and_static_public_interface() -> None:
    """A consumer can import and type-check the supported wheel interface."""
    tmp_dir = tmp_dir_fixture()
    repository = Path.cwd()
    distribution_dir = tmp_dir / "dist"
    target_dir = tmp_dir / "installed"

    built = _run(
        ["uv", "build", "--wheel", "--out-dir", str(distribution_dir)],
        cwd=repository,
    )
    assert_eq(built.returncode, 0, msg=built.stderr)
    wheels = list(distribution_dir.glob("*.whl"))
    assert_eq(len(wheels), 1)
    wheel = wheels[0]

    members = _wheel_members(wheel)
    assert_true("snektest/__init__.pyi" in members)
    assert_true("snektest/py.typed" in members)

    installed = _run(
        [
            "uv",
            "pip",
            "install",
            "--target",
            str(target_dir),
            "--no-deps",
            str(wheel),
        ],
        cwd=tmp_dir,
    )
    assert_eq(installed.returncode, 0, msg=installed.stderr)

    installed_project = tmp_dir / "installed-project"
    installed_tests = installed_project / "checks"
    installed_tests.mkdir(parents=True)
    _ = (installed_project / "pyproject.toml").write_text(
        '[tool.snektest]\ntest_paths = ["checks"]\n',
        encoding="utf-8",
    )
    consumer = installed_tests / "test_consumer.py"
    consumer.write_text(
        dedent("""
            from asyncio import create_task
            from collections.abc import AsyncGenerator, Generator
            import json
            import logging
            import re
            from typing import assert_type
            from pathlib import Path

            from hypothesis import strategies as st

            import snektest
            from snektest import (
                CollectedTest,
                CollectionResult,
                ExceptionDiagnostic,
                FixtureError,
                LogCapture,
                RunResult,
                Scope,
                SnektestError,
                TestResult,
                assert_eq,
                assert_raises,
                assert_raises_group,
                capture_logs,
                cases,
                collect,
                fixture,
                run,
                skip,
                temporary_directory,
                test,
                test_graphql,
                test_hypothesis,
                test_schema,
                test_schema_workflow,
                xfail,
            )
            from snektest.assertions import assert_group_members
            from snektest.cli import run_tests_programmatic
            from snektest.junit import build_junit_xml
            from snektest.models import FilterItem
            from snektest.structured import SUPPORTED_SCHEMA_VERSIONS

            async def structured_result(path: str) -> str:
                completed_run: RunResult = await run_tests_programmatic(
                    [FilterItem(path)]
                )
                return build_junit_xml(completed_run)

            async def runner_types(path: Path, selector: str) -> RunResult:
                assert_type(await collect(path), CollectionResult)
                collected = await collect([path, selector], keyword="case", mark="fast")
                assert_type(collected, CollectionResult)
                assert_type(collected.tests, tuple[CollectedTest, ...])
                assert_type(collected.selectors, tuple[str, ...])
                assert_type(collected.output, str)
                assert_type(collected.warnings, tuple[str, ...])
                row = collected.tests[0]
                assert_type(row.selector, str)
                assert_type(row.path, Path)
                assert_type(row.function_name, str)
                assert_type(row.case_id, str | None)
                assert_type(row.line, int | None)
                assert_type(row.registration_line, int | None)
                assert_type(row.markers, tuple[str, ...])
                assert_type(row.ordinal, int)
                assert_type(row.mutex, str | None)
                assert_type(row.expected_failure_reason, str | None)

                assert_type(await run(selector, workers=1), RunResult)
                completed = await run(collected.selectors, workers="auto", timeout=3.0)
                assert_type(completed, RunResult)
                assert_type(completed.test_results, list[TestResult])
                assert_type(completed.rerun_selectors, tuple[str, ...])
                outcome = completed.test_results[0]
                assert_type(outcome.selector, str)
                diagnostic = outcome.exception
                assert_type(diagnostic, ExceptionDiagnostic | None)
                if diagnostic is not None:
                    assert_type(diagnostic, ExceptionDiagnostic)
                    assert_type(diagnostic.message, str)
                return completed

            @fixture(scope=Scope.SESSION)
            def value() -> Generator[int]:
                yield 1

            @fixture
            async def label(prefix: str, *, suffix: str) -> AsyncGenerator[str]:
                yield prefix + suffix

            @fixture(scope=Scope.SESSION)
            async def session_label() -> AsyncGenerator[str]:
                yield "session"

            @fixture(scope=Scope.RUN)
            async def run_port() -> AsyncGenerator[int]:
                yield 8000

            @cases(mark="fast", mutex="parameter-types")
            def parameter_types(
                first: int, second: str, third: bool, /, *, name: str, repeat: int = 1,
            ) -> None:
                assert_eq((first, second, third, name, repeat), (1, "two", True, "row", 1))

            parameter_types.case("one-two", 1, "two", True, name="row")
            # This row would fail if exact selection accidentally executed it.
            parameter_types.case("collect-only", 2, "three", False, name="another", repeat=3)

            @test
            async def owned_path() -> None:
                root = temporary_directory(base=Path.cwd(), retention="never")
                assert_type(root, Path)
                assert_eq(root.is_dir(), True)
                assert_type(value(), int)
                assert_eq(value(), 1)
                name = await label("installed-", suffix="fixture")
                assert_type(name, str)
                assert_eq(name, "installed-fixture")
                assert_eq(assert_type(await session_label(), str), "session")
                assert_eq(assert_type(await run_port(), int), 8000)
                headers = await create_task(api_headers())
                assert_type(headers, dict[str, str])
                assert_eq(headers, {"x-consumer": "installed"})

            @fixture
            def api_url() -> Generator[str]:
                yield "http://127.0.0.1:8000"

            @fixture(scope="function")
            async def api_headers() -> AsyncGenerator[dict[str, str]]:
                yield {"x-consumer": "installed"}

            async def workflow_url() -> str:
                return "http://127.0.0.1:8000"

            def schema_provider_types() -> None:
                # Analyze the declarations without loading schemas or making HTTP requests.
                _ = test_schema("openapi.json", base_url=api_url, headers=api_headers)
                _ = test_schema_workflow("openapi.json", base_url=workflow_url)
                _ = test_graphql("schema.graphql", url="http://127.0.0.1:8000/graphql",
                                 headers=api_headers)

            @test(xfail="known defect")
            def expected_outcome() -> None:
                xfail("known defect")

            @test()
            def conditional_outcome() -> None:
                skip("optional dependency unavailable")

            @test_hypothesis(
                st.integers(),
                st.text(),
                st.booleans(),
                st.binary(),
                st.floats(),
                st.none(),
            )
            async def strategy_types(
                first: int,
                second: str,
                third: bool,
                fourth: bytes,
                fifth: float,
                sixth: None,
            ) -> None:
                pass

            @test_hypothesis(st.none(), st.none(), st.none(), st.none(), st.none(), st.none(), st.none())
            def seven_strategy_types(*values: None) -> None:
                pass

            @test_hypothesis(suffix=st.text(), raw=st.text(), mark="fast", mutex="property-types")
            async def named_strategy_types(*, raw: str, suffix: str) -> None:
                pass

            async def property_callable_types() -> None:
                assert_type(await strategy_types(), None)
                assert_type(seven_strategy_types(), None)
                assert_type(await named_strategy_types(), None)

            with capture_logs("installed.consumer", level=logging.INFO) as captured:
                assert_type(captured, LogCapture)
                logging.getLogger("installed.consumer").info("installed capture")
            assert_type(captured.records, tuple[logging.LogRecord, ...])
            assert_type(captured.messages, tuple[str, ...])

            class FieldError(ValueError):
                code: int = 7

            with assert_raises(FieldError, match=re.compile("field", re.IGNORECASE)) as caught:
                raise FieldError("FIELD")
            assert_type(caught.exception, FieldError)
            code: int = caught.exception.code

            with assert_raises(ValueError, TypeError, match="message") as multiple:
                raise TypeError("message")
            assert_type(multiple.exception, ValueError | TypeError)

            class MissingField(KeyError):
                field: str = "port"

            class NestedFields(ExceptionGroup[Exception]):
                pass

            def group_assertion_types(group: ExceptionGroup[Exception]) -> None:
                with assert_raises_group(FieldError, MissingField, TypeError, OSError, RuntimeError, NestedFields) as captured_group:
                    raise group
                assert_type(captured_group.exception, ExceptionGroup[Exception])
                assert_type(captured_group.exceptions, tuple[FieldError, MissingField, TypeError, OSError, RuntimeError, NestedFields])
                bad, missing, _, _, _, nested = captured_group.exceptions
                assert_type(bad.code, int)
                assert_type(missing.field, str)
                matched = assert_group_members(nested, MissingField, FieldError, TypeError, OSError, RuntimeError, NestedFields)
                assert_type(matched, tuple[MissingField, FieldError, TypeError, OSError, RuntimeError, NestedFields])
                nested_missing, nested_bad, _, _, _, _ = matched
                assert_type(nested_missing.field, str)
                assert_type(nested_bad.code, int)

                with assert_raises_group(FieldError, FieldError, FieldError, FieldError, FieldError, FieldError, MissingField) as many:
                    raise group
                assert_type(many.exceptions, tuple[FieldError | MissingField, ...])
                assert_type(
                    assert_group_members(group, FieldError, FieldError, FieldError, FieldError, FieldError, FieldError, MissingField),
                    tuple[FieldError | MissingField, ...],
                )

            with assert_raises(FixtureError):
                _ = value()

            scope: Scope = Scope.SESSION
            public_error: type[SnektestError] = FixtureError
            retired = ("Param", "Fixture", "AsyncFixture", "load_fixture", "UnreachableError")
            print(json.dumps({
                "all": snektest.__all__,
                "retired": [
                    name for name in retired
                    if hasattr(snektest, name) or name in snektest.__all__
                ],
                "error": public_error.__name__,
                "scope": scope.value,
                "exception_code": code,
                "schemas": SUPPORTED_SCHEMA_VERSIONS,
                "messages": captured.messages,
            }))
        """),
    )
    execute_consumer = (
        "import runpy, sys; "
        f"sys.path.insert(0, {str(target_dir)!r}); "
        f"runpy.run_path({str(consumer)!r}, run_name='__main__')"
    )
    executed = _run(
        [sys.executable, "-I", "-c", execute_consumer],
        cwd=tmp_dir,
    )
    assert_eq(executed.returncode, 0, msg=executed.stderr)
    payload = json.loads(executed.stdout)
    assert_eq((payload["scope"], payload["exception_code"]), ("session", 7))
    assert_eq(payload["error"], "FixtureError")
    assert_eq(payload["schemas"], [1])
    assert_eq(payload["messages"], ["installed capture"])
    assert_true(
        set(payload["all"])
        >= {
            "CollectedTest",
            "CollectionResult",
            "ExceptionDiagnostic",
            "LogCapture",
            "RunResult",
            "TestResult",
            "assert_group_members",
            "assert_raises_group",
            "capture_logs",
            "cases",
            "collect",
            "run",
            "temporary_directory",
            "SnektestError",
            "skip",
            "xfail",
        }
    )
    assert_eq(payload["retired"], [])
    installed_test = installed_tests / "test_installed_collection.py"
    installed_test.write_text(
        dedent("""
            from snektest import test

            @test
            def test_installed_case() -> None:
                raise RuntimeError("collect-only executed the body")
        """),
        encoding="utf-8",
    )
    collect_only = _run(
        [
            sys.executable,
            "-I",
            "-c",
            (
                "import sys; "
                f"sys.path.insert(0, {str(target_dir)!r}); "
                "from snektest.cli import main; "
                "sys.argv = ['snektest', '--collect-only']; "
                "main()"
            ),
        ],
        cwd=installed_project,
    )
    assert_eq(collect_only.returncode, 0, msg=collect_only.stderr)
    installed_selector = (
        f"{Path('checks') / 'test_installed_collection.py'}::test_installed_case"
    )
    assert_in(installed_selector, collect_only.stdout)
    relative_consumer = consumer.relative_to(installed_project)
    assert_in(f"{relative_consumer}::parameter_types[one-two]", collect_only.stdout)
    assert_in(
        f"{relative_consumer}::parameter_types[collect-only]", collect_only.stdout
    )

    type_checker = Path(sys.executable).with_name("ty")
    checked = _check_types(type_checker, target_dir, consumer)
    assert_eq(checked.returncode, 0, msg=checked.stdout + checked.stderr)

    filters = [f"{consumer}::parameter_types[one-two]", f"{consumer}::owned_path"]
    executed_selected_tests = _run(
        [
            sys.executable,
            "-I",
            "-c",
            (
                "import asyncio, sys; "
                f"sys.path.insert(0, {str(target_dir)!r}); "
                "from snektest import assert_eq; "
                "from snektest.cli import run_tests_programmatic; "
                "from snektest.junit import build_junit_xml; "
                "from snektest.models import FilterItem; "
                f"result = asyncio.run(run_tests_programmatic([FilterItem(raw) for raw in {filters!r}])); "
                "assert_eq(result.passed, 2, msg=build_junit_xml(result)); "
                "sys.exit(result.exit_code)"
            ),
        ],
        cwd=tmp_dir,
    )
    assert_eq(
        executed_selected_tests.returncode,
        0,
        msg=executed_selected_tests.stdout + executed_selected_tests.stderr,
    )

    _check_invalid_authoring_types(type_checker, target_dir, tmp_dir)
    _check_invalid_assertion_types(type_checker, target_dir, tmp_dir)
    _check_invalid_runner_types(type_checker, target_dir, tmp_dir)
    _check_installed_typing_contract(type_checker, target_dir, tmp_dir)


def _check_types(
    type_checker: Path, target_dir: Path, source: Path, *, output_format: str = "full"
) -> subprocess.CompletedProcess[str]:
    return _run(
        [
            str(type_checker),
            "check",
            "--python",
            sys.executable,
            "--extra-search-path",
            str(target_dir),
            "--error",
            "all",
            "--config",
            "analysis.strict-equality-semantics=true",
            "--config",
            "analysis.strict-generic-narrowing=true",
            "--output-format",
            output_format,
            str(source),
        ],
        cwd=source.parent,
    )


def _check_rejected_types(type_checker: Path, target_dir: Path, source: Path) -> None:
    rejected = _check_types(type_checker, target_dir, source, output_format="gitlab")
    diagnostics = rejected.stdout + rejected.stderr
    assert_eq(rejected.returncode, 1, msg=diagnostics)
    expected = [
        (line_number, rule)
        for line_number, line in enumerate(
            source.read_text(encoding="utf-8").splitlines(), 1
        )
        for rule in line.partition("# expect: ")[2].split()
    ]
    observed = [
        (diagnostic["location"]["positions"]["begin"]["line"], diagnostic["check_name"])
        for diagnostic in json.loads(rejected.stdout)
    ]
    assert_eq(sorted(observed), sorted(expected), msg=diagnostics)


def _check_invalid_runner_types(
    type_checker: Path, target_dir: Path, tmp_dir: Path
) -> None:
    """Reject invalid runner arguments and mutation of the collection snapshot."""
    source = tmp_dir / "invalid_runner_consumer.py"
    source.write_text(
        dedent("""
            from snektest import collect, run

            async def invalid_runner_calls() -> None:
                _ = await collect()  # expect: missing-argument
                _ = await run()  # expect: missing-argument
                _ = await collect(123)  # expect: invalid-argument-type
                _ = await run([123])  # expect: invalid-argument-type
                _ = await collect("tests", mark="typo")  # expect: invalid-argument-type
                _ = await run("tests", workers="many")  # expect: invalid-argument-type
                _ = await run("tests", workers=1.5)  # expect: invalid-argument-type
                _ = await run("tests", typing_config="ty.toml")  # expect: invalid-argument-type
                _ = collect("tests").tests  # expect: missing-attribute

                collection = await collect("tests")
                row = collection.tests[0]
                row.selector = "unexpected"  # expect: invalid-assignment
                collection.tests = (row,)  # expect: invalid-assignment
                collection.tests.append(row)  # expect: missing-attribute

                completed = await run(collection.selectors)
                _ = completed.test_results[0].exception.message  # expect: missing-union-attribute
        """),
        encoding="utf-8",
    )
    _check_rejected_types(type_checker, target_dir, source)


def _check_invalid_authoring_types(
    type_checker: Path, target_dir: Path, tmp_dir: Path
) -> None:
    """Reject invalid fixture, decorator, log and directory arguments in the wheel."""
    invalid_consumer = tmp_dir / "invalid_consumer.py"
    invalid_consumer.write_text(
        dedent("""
            from collections.abc import AsyncGenerator, Generator

            from hypothesis import strategies as st

            from snektest import AsyncFixture  # expect: missing-module-member
            from snektest import Fixture  # expect: missing-module-member
            from snektest import Param as RetiredParam  # expect: missing-module-member
            from snektest import load_fixture  # expect: missing-module-member
            from snektest import (
                capture_logs, cases, fixture, temporary_directory, test,
                test_graphql, test_hypothesis, test_schema, test_schema_workflow,
            )
            from snektest.models import Param

            capture_logs(42)  # expect: invalid-argument-type
            capture_logs("consumer", level="DEBUG")  # expect: invalid-argument-type
            temporary_directory(base=42)  # expect: invalid-argument-type
            temporary_directory(retention="typo")  # expect: invalid-argument-type

            _ = fixture(scope="invalid")  # expect: no-matching-overload

            @fixture(scope="session")  # expect: no-matching-overload
            def invalid_session(value: int) -> Generator[int]:
                yield value

            @fixture(scope="run")  # expect: no-matching-overload
            async def invalid_run(value: int) -> AsyncGenerator[int]:
                yield value

            @fixture
            async def resource(*, value: int) -> AsyncGenerator[int]:
                yield value

            missing_await: int = resource(value=1)  # expect: invalid-assignment
            _ = resource(value="1")  # expect: invalid-argument-type

            @fixture(scope="function")
            async def configured_resource() -> AsyncGenerator[int]:
                yield 2

            @fixture(scope="session")
            async def session_resource() -> AsyncGenerator[int]:
                yield 3

            @fixture(scope="run")
            async def run_resource() -> AsyncGenerator[int]:
                yield 4

            async def forgotten_fixture_awaits() -> None:
                resource(value=1)  # expect: unused-coroutine
                configured_resource()  # expect: unused-coroutine
                session_resource()  # expect: unused-coroutine
                run_resource()  # expect: unused-coroutine

            _ = test([Param(value=1, name="one")])  # expect: invalid-argument-type

            def needs_input(value: int) -> None:
                pass

            _ = test(needs_input)  # expect: invalid-argument-type

            @cases
            def rows(first: int, second: str, third: bool, /, *, name: str) -> None:
                pass

            rows.case("bad-third", 1, "two", "wrong", name="row")  # expect: invalid-argument-type
            rows.case("missing-name", 1, "two", True)  # expect: missing-argument
            rows.case("unknown-keyword", 1, "two", True, name="row", typo=1)  # expect: unknown-argument

            async def async_url() -> str:
                return "http://127.0.0.1:8000"

            def url_needs_input(port: int) -> str:
                return f"http://127.0.0.1:{port}"

            def invalid_headers() -> dict[str, int]:
                return {"x-consumer": 1}

            _ = test_schema("openapi.json", base_url=async_url())  # expect: invalid-argument-type
            _ = test_schema_workflow("openapi.json", base_url=url_needs_input)  # expect: invalid-argument-type
            _ = test_graphql("schema.graphql", url=async_url, headers=invalid_headers)  # expect: invalid-argument-type

            @test_hypothesis(st.integers())  # expect: invalid-argument-type
            def invalid_strategy(value: str) -> None:
                pass

            nothing = st.none()

            @test_hypothesis(nothing, nothing, nothing, nothing, nothing, st.integers())  # expect: invalid-argument-type
            def invalid_sixth_strategy(a: None, b: None, c: None, d: None, e: None, f: str) -> None:
                pass

            class FakeStrategy:
                def example(self) -> str:
                    return "not a strategy"

            _ = test_hypothesis(FakeStrategy())  # expect: invalid-argument-type
            _ = test_hypothesis(raw=42)  # expect: invalid-argument-type
            _ = test_hypothesis(st.text(), suffix=st.text())  # expect: no-matching-overload
            _ = test_hypothesis(nothing, nothing, nothing, nothing, nothing, nothing, nothing, 42)  # expect: invalid-argument-type

            @test_hypothesis(nothing, nothing, nothing, nothing, nothing, nothing, nothing)
            def property_without_arguments(*values: None) -> None:
                pass

            property_without_arguments(None)  # expect: too-many-positional-arguments
        """),
        encoding="utf-8",
    )
    _check_rejected_types(type_checker, target_dir, invalid_consumer)


def _check_invalid_assertion_types(
    type_checker: Path,
    target_dir: Path,
    tmp_dir: Path,
) -> None:
    """Verify invalid exception assertions against the installed wheel signatures."""
    source = tmp_dir / "invalid_assertion_consumer.py"
    source.write_text(
        dedent("""
            import re
            from asyncio import CancelledError

            from snektest import assert_group_members, assert_raises
            from snektest.assertions import assert_raises_group

            _ = assert_raises(ValueError, match=b"bytes")  # expect: invalid-argument-type
            _ = assert_raises(ValueError, match=re.compile(b"bytes"))  # expect: invalid-argument-type
            _ = assert_raises(ValueError, match=42)  # expect: invalid-argument-type

            class FieldError(ValueError):
                field: str = "port"

            def invalid_group_types(group: ExceptionGroup[Exception]) -> None:
                _ = assert_raises_group()  # expect: no-matching-overload
                _ = assert_raises_group(BaseException)  # expect: no-matching-overload
                _ = assert_raises_group(ValueError())  # expect: no-matching-overload
                _ = assert_raises_group(ValueError, match="message")  # expect: no-matching-overload
                _ = assert_group_members(group)  # expect: no-matching-overload
                _ = assert_group_members(group, CancelledError)  # expect: no-matching-overload
                _ = assert_group_members(ValueError(), ValueError)  # expect: no-matching-overload
                with assert_raises_group(FieldError, TypeError) as caught:
                    raise group
                _, wrong = caught.exceptions
                _ = wrong.field  # expect: missing-attribute
                _, wrong_member = assert_group_members(group, FieldError, TypeError)
                _ = wrong_member.field  # expect: missing-attribute
        """),
        encoding="utf-8",
    )
    _check_rejected_types(type_checker, target_dir, source)


def _check_installed_typing_contract(
    type_checker: Path, target_dir: Path, tmp_dir: Path
) -> None:
    """Static runs use the installed interface and its import search location."""
    (target_dir / "installed_dependency.py").write_text(
        "def identity(value: int) -> int:\n    return value\n", encoding="utf-8"
    )
    source = tmp_dir / "test_installed_typing.py"
    source.write_text(
        dedent("""
            from typing import assert_type
            from installed_dependency import identity
            from snektest import assert_type_error, test_typing

            @test_typing
            def consumer(symbolic: int) -> None:
                assert_type(identity(symbolic), int)
                with assert_type_error("invalid-argument-type"):
                    identity("wrong")
        """),
        encoding="utf-8",
    )
    normal = _check_types(type_checker, target_dir, source)
    assert_eq(normal.returncode, 0, msg=normal.stdout + normal.stderr)
    # This is a non-standard --target installation, not an interpreter site.
    # Match the ordinary ty invocation's explicit dependency root rather than
    # relying on the framework to expose its entire hosting directory.
    config = tmp_dir / "installed-typing.toml"
    config.write_text(
        f"[environment]\nextra-paths = [{json.dumps(str(target_dir))}]\n",
        encoding="utf-8",
    )
    static = _run(
        [
            sys.executable,
            "-I",
            "-c",
            (
                "import sys; "
                f"sys.path.insert(0, {str(target_dir)!r}); "
                "from snektest.cli import main; "
                f"sys.argv = ['snektest', '--json-output', '--typing-config', {str(config)!r}, {str(source)!r}]; main()"
            ),
        ],
        cwd=tmp_dir,
    )
    assert_eq(static.returncode, 0, msg=static.stdout + static.stderr)
    assert_eq(json.loads(static.stdout)["passed"], 1)

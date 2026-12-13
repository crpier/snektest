"""Exercise case declarations in real consumer modules, locally and with workers."""

import json
import shlex
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from textwrap import dedent
from typing import Any, cast

from snektest import assert_eq, assert_in, test

_WORKERS = ("--workers", "2")


def _write_test(project: Path, source: str) -> Path:
    path = project / "test_consumer.py"
    _ = path.write_text(dedent(source).lstrip("\n"), encoding="utf-8")
    return path


def _run(project: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "snektest", *args],
        cwd=project,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


def _run_json(project: Path, exit_code: int, *args: str) -> dict[str, Any]:
    result = _run(project, "--json-output", *args)
    assert_eq(result.returncode, exit_code, msg=result.stdout + result.stderr)
    return cast("dict[str, Any]", json.loads(result.stdout))


def _source_line(path: Path, source: str) -> int:
    return next(
        line
        for line, text in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if text.strip() == source
    )


def _assert_collection_error(document: dict[str, Any]) -> None:
    assert_eq(document["kind"], "error")
    assert_eq(document["error"]["category"], "collection")


def _assert_error_site(document: dict[str, Any], path: Path, source: str) -> None:
    _assert_collection_error(document)
    error = document["error"]
    assert_in(
        (path.resolve(), _source_line(path, source)),
        [
            (Path(frame["file"]).resolve(), frame["line"])
            for diagnostic in (error, error["cause"])
            if diagnostic is not None
            for frame in diagnostic["traceback"]
        ],
        msg=error["message"],
    )


@test(mark="slow")
def test_cases_collect_and_run_exact_repeated_selectors() -> None:
    """Preserve Python argument binding, row order, and occurrence order."""
    with TemporaryDirectory() as tmp:
        project = Path(tmp)
        path = _write_test(
            project,
            """
            import asyncio
            from snektest import assert_is, cases, test

            class Payload:
                def __call__(self) -> None:
                    raise RuntimeError("a callable case input is data, not a provider")

            payload = Payload()

            @test
            def test_bare(value: int = 9) -> None:
                print(f"bare:{value}")

            @test()
            async def test_parentheses() -> None:
                await asyncio.sleep(0)
                print("parentheses")

            @cases(mark="fast")
            async def test_compute(
                item: object, /, offset: int = 2, *extra: int,
                name: str = "default", **flags: bool,
            ) -> None:
                await asyncio.sleep(0)
                assert_is(item, payload)
                print(f"{name}:{offset + sum(extra)}:{flags.get('active', False)}")

            test_compute.case("z custom", payload, 3, 4, name="override", active=True)
            test_compute.case("defaults", payload)
            test_compute.case("omitted", payload, offset=0, name="filtered")
            """,
        )
        bare = f"{path.name}::test_bare"
        parentheses = f"{path.name}::test_parentheses"
        custom = f"{path.name}::test_compute[z custom]"
        defaults = f"{path.name}::test_compute[defaults]"
        omitted = f"{path.name}::test_compute[omitted]"

        collected = _run_json(project, 0, "--collect-only", path.name)
        assert_eq(collected["kind"], "collection")
        assert_eq(collected["collection_output"], "")
        assert_eq(
            [(entry["name"], entry["markers"]) for entry in collected["tests"]],
            [
                (bare, []),
                (parentheses, []),
                *((s, ["fast"]) for s in (custom, defaults, omitted)),
            ],
        )

        for mode in ((), _WORKERS):
            selected = _run_json(
                project, 0, "--collect-only", *mode, defaults, custom, defaults
            )
            assert_eq(
                [entry["name"] for entry in selected["tests"]],
                [defaults, custom, defaults],
            )
            completed = _run_json(
                project, 0, *mode, bare, defaults, custom, parentheses, defaults
            )
            assert_eq(completed["selected_tests"], 5)
            assert_eq(
                [
                    (entry["name"], entry["captured_output"].strip())
                    for entry in completed["tests"]
                ],
                [
                    (bare, "bare:9"),
                    (defaults, "default:2:False"),
                    (custom, "override:7:True"),
                    (parentheses, "parentheses"),
                    (defaults, "default:2:False"),
                ],
            )


@test(mark="slow")
def test_case_options_reach_worker_selection_scheduling_and_results() -> None:
    with TemporaryDirectory() as tmp:
        project = Path(tmp)
        path = _write_test(
            project,
            """
            import asyncio
            from pathlib import Path
            from snektest import assert_true, cases, test

            LOCK = Path("in-use")
            RELEASE = Path("released")

            @cases(mark="medium", mutex="shared", xfail="known defect")
            async def test_shared(should_pass: bool) -> None:
                # With two workers, a simultaneous row either collides at mkdir
                # or takes both slots and prevents the release test from running.
                LOCK.mkdir()
                try:
                    while not RELEASE.exists():
                        await asyncio.sleep(0.01)
                    assert_true(should_pass)
                finally:
                    LOCK.rmdir()

            test_shared.case("broken", False)
            test_shared.case("fixed", True)

            @test(mark="medium")
            def test_release() -> None:
                RELEASE.touch()
            """,
        )
        completed = _run_json(
            project, 1, *_WORKERS, "--mark", "medium", "--timeout", "10", path.name
        )
        assert_eq(
            [
                (entry["name"], entry["status"], entry["markers"])
                for entry in completed["tests"]
            ],
            [
                (f"{path.name}::test_shared[broken]", "expected_failure", ["medium"]),
                (f"{path.name}::test_shared[fixed]", "unexpected_pass", ["medium"]),
                (f"{path.name}::test_release", "passed", ["medium"]),
            ],
            msg=str(completed),
        )
        assert_eq(
            [entry["reason"] for entry in completed["tests"][:2]], ["known defect"] * 2
        )


@test(mark="slow")
def test_bad_bindings_fail_at_the_registration_call() -> None:
    with TemporaryDirectory() as tmp:
        project = Path(tmp)
        for call in (
            'test_row.case("missing", 1, name="x")',
            'test_row.case("missing-keyword", 1, 2)',
            'test_row.case("positional-only", first=1, value=2, name="x")',
            'test_row.case("unknown", 1, 2, name="x", unknown=3)',
            'test_row.case("multiple", 1, 2, name="x", value=3)',
        ):
            path = _write_test(
                project,
                f"""
                from snektest import cases

                @cases
                def test_row(first: int, /, value: int, *, name: str) -> None:
                    pass

                test_row.case("valid", 1, 2, name="x")
                {call}
                """,
            )
            rejected = _run_json(
                project, 2, "--collect-only", f"{path.name}::test_row[valid]"
            )
            _assert_error_site(rejected, path, call)


@test(mark="slow")
def test_signature_binding_does_not_evaluate_deferred_annotations() -> None:
    with TemporaryDirectory() as tmp:
        project = Path(tmp)
        source = dedent("""
            from typing import TYPE_CHECKING

            from snektest import assert_eq, cases, test

            if TYPE_CHECKING:
                Deferred = int

            @test
            def test_default(value: Deferred = 3) -> None:
                assert_eq(value, 3)

            @cases
            def test_row(value: Deferred, /, *, expected: Deferred) -> None:
                assert_eq(value, expected)

            test_row.case("valid", 7, expected=7)
        """)
        path = _write_test(project, source)
        selector = f"{path.name}::test_row[valid]"
        collected = _run_json(project, 0, "--collect-only", selector)
        assert_eq([entry["name"] for entry in collected["tests"]], [selector])
        completed = _run_json(project, 0, path.name)
        assert_eq(completed["passed"], 2)

        call = 'test_row.case("missing-keyword", 7)'
        _ = _write_test(project, f"{source}{call}\n")
        rejected = _run_json(project, 2, "--collect-only", selector)
        _assert_error_site(rejected, path, call)
        assert_in("does not match the test signature", rejected["error"]["message"])
        assert_in("'expected'", rejected["error"]["message"])


@test(mark="slow")
def test_invalid_and_duplicate_case_ids_are_collection_errors() -> None:
    with TemporaryDirectory() as tmp:
        project = Path(tmp)
        for case_id in ("", "a, b", "a[b", "a]b", 42, "existing"):
            call = f"test_row.case({case_id!r}, 2)"
            path = _write_test(
                project,
                f"""
                from snektest import cases

                @cases
                def test_row(value: int) -> None:
                    pass

                test_row.case("existing", 1)
                {call}
                """,
            )
            rejected = _run_json(project, 2, path.name)
            _assert_error_site(rejected, path, call)


@test(mark="slow")
def test_unselected_invalid_declarations_are_not_empty_selections() -> None:
    with TemporaryDirectory() as tmp:
        project = Path(tmp)
        for declaration in (
            '@cases(mark="slow")\ndef test_invalid(value: int) -> None: pass',
            '@test(mark="slow")\ndef test_invalid(value: int) -> None: pass',
        ):
            path = _write_test(
                project,
                "from snektest import cases, test\n\n"
                '@test(mark="fast")\ndef test_good() -> None: pass\n\n'
                f"{declaration}\n",
            )
            for selection in (
                (f"{path.name}::test_good",),
                ("--allow-empty", "--mark", "fast", path.name),
            ):
                rejected = _run_json(project, 2, *selection)
                _assert_collection_error(rejected)
                assert_in("test_invalid", rejected["error"]["message"])


@test(mark="slow")
def test_case_registrar_is_not_callable_or_open_during_execution() -> None:
    with TemporaryDirectory() as tmp:
        project = Path(tmp)
        path = _write_test(
            project,
            """
            from snektest import BadRequestError, assert_eq, assert_raises, cases, test

            @cases
            def test_row(value: int) -> None:
                assert_eq(value, 1)

            test_row.case("original", 1)

            @test
            def test_probe() -> None:
                with assert_raises(TypeError):
                    test_row(1)
                with assert_raises(BadRequestError):
                    test_row.case("late", 2)
            """,
        )
        completed = _run_json(project, 0, path.name)
        assert_eq(completed["passed"], 2)


@test(mark="slow")
def test_foreign_registration_during_declaring_module_import_is_rejected() -> None:
    with TemporaryDirectory() as tmp:
        project = Path(tmp)
        package = project / "suite"
        package.mkdir()
        (package / "__init__.py").touch()
        path = _write_test(
            package,
            """
            from snektest import cases

            @cases
            def test_row(value: int) -> None:
                pass

            test_row.case("original", 1)
            from . import foreign
            """,
        )
        foreign = package / "foreign.py"
        call = 'test_row.case("foreign", 2)'
        _ = foreign.write_text(
            f"from .test_consumer import test_row\n{call}\n", encoding="utf-8"
        )
        rejected = _run_json(project, 2, str(path.relative_to(project)))
        _assert_error_site(rejected, foreign, call)


@test(mark="slow")
def test_early_package_sibling_cases_are_validated_and_owned() -> None:
    with TemporaryDirectory() as tmp:
        project = Path(tmp)
        package = project / "suite"
        package.mkdir()
        _ = (package / "__init__.py").write_text(
            "from . import test_sibling\n", encoding="utf-8"
        )
        sibling = package / "test_sibling.py"
        sibling_source = dedent("""
            from snektest import assert_eq, cases

            @cases
            def test_row(value: int) -> None:
                assert_eq(value, 7)

            test_row.case("early", 7)
        """)
        _ = sibling.write_text(sibling_source, encoding="utf-8")
        consumer = _write_test(
            package,
            """
            from snektest import cases
            from .test_sibling import test_row

            @cases
            def test_local() -> None:
                pass

            test_local.case("local")
            """,
        )
        primary_file = consumer.relative_to(project).as_posix()
        sibling_file = sibling.relative_to(project).as_posix()
        sibling_selector = f"{sibling_file}::test_row[early]"
        collected = _run_json(project, 0, "--collect-only", primary_file, sibling_file)
        assert_eq(
            [entry["name"].replace("\\", "/") for entry in collected["tests"]],
            [f"{primary_file}::test_local[local]", sibling_selector],
        )
        completed = _run_json(project, 0, *_WORKERS, primary_file, sibling_selector)
        assert_eq(completed["passed"], 2)

        with sibling.open("a", encoding="utf-8") as source:
            _ = source.write("\n@cases\ndef test_empty() -> None:\n    pass\n")
        rejected = _run_json(
            project, 2, "--collect-only", "--allow-empty", primary_file
        )
        _assert_collection_error(rejected)
        assert_in("@cases test `test_empty`", rejected["error"]["message"])
        assert_in("test_sibling.py", rejected["error"]["message"])
        assert_in("must register at least one case", rejected["error"]["message"])


@test(mark="slow")
def test_registration_limit_is_checked_before_selection() -> None:
    with TemporaryDirectory() as tmp:
        project = Path(tmp)
        source = dedent("""
            from snektest import cases

            @cases
            def test_other() -> None:
                pass

            test_other.case("independent")

            @cases
            def test_row(value: int) -> None:
                pass

            for value in range(10_000):
                test_row.case(f"row-{value}", value)
        """)
        path = _write_test(project, source)
        last = f"{path.name}::test_row[row-9999]"
        collected = _run_json(project, 0, "--collect-only", last)
        assert_eq([entry["name"] for entry in collected["tests"]], [last])

        call = 'test_row.case("overflow", 10_000)'
        _ = _write_test(project, f"{source}{call}\n")
        rejected = _run_json(project, 2, "--collect-only", last)
        _assert_error_site(rejected, path, call)


@test(mark="slow")
def test_failing_case_displays_registration_line_and_copyable_rerun() -> None:
    with TemporaryDirectory(prefix="case diagnostics ") as tmp:
        project = Path(tmp)
        path = _write_test(
            project,
            """
            from snektest import assert_eq, cases

            @cases
            def test_measurement(value: int) -> None:
                assert_eq(value, 1, msg="consumer body mismatch")

            test_measurement.case("normal", 1)
            test_measurement.case("retry path", 0)
            """,
        )
        selector = f"{path}::test_measurement[retry path]"
        body_line = _source_line(
            path, 'assert_eq(value, 1, msg="consumer body mismatch")'
        )
        case_line = _source_line(path, 'test_measurement.case("retry path", 0)')
        for mode in ((), _WORKERS):
            result = _run(project, *mode, selector)
            assert_eq(result.returncode, 1, msg=result.stdout + result.stderr)
            assert_in("consumer body mismatch", result.stdout)
            assert_in(f"line {body_line}, in test_measurement", result.stdout)
            locations = [
                line.removeprefix("Case: ").rpartition(":")
                for line in map(str.strip, result.stdout.splitlines())
                if line.startswith("Case: ")
            ]
            assert_in(
                (path.resolve(), str(case_line)),
                [
                    ((project / filename).resolve(), number)
                    for filename, _, number in locations
                ],
            )
            commands = [
                shlex.split(line.removeprefix("Rerun: "))
                for line in map(str.strip, result.stdout.splitlines())
                if line.startswith("Rerun: ")
            ]
            assert_eq(len(commands), 1, msg=result.stdout)
            assert_eq(commands[0][:3], ["python", "-m", "snektest"])
            assert_eq(commands[0][3:-1], list(mode), msg=result.stdout)
            filename, _, case = commands[0][-1].partition("::")
            assert_eq((project / filename).resolve(), path.resolve())
            assert_eq(case, "test_measurement[retry path]")
            rerun = _run_json(project, 1, *commands[0][3:])
            assert_eq(
                [
                    (entry["name"].split("::", 1)[1], entry["status"])
                    for entry in rerun["tests"]
                ],
                [(case, "failed")],
            )

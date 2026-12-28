"""Exercise the top-level async collection and runner API from an embedding app."""

lazy import os
lazy import subprocess
lazy import sys
lazy from pathlib import Path
lazy from textwrap import dedent
lazy from typing import Literal

lazy from snektest import (
    CollectionError,
    assert_eq,
    assert_false,
    assert_in,
    assert_raises,
    cases,
    collect,
    skip,
    temporary_directory,
    test,
)


def _write(root: Path, name: str, source: str) -> None:
    _ = (root / name).write_text(dedent(source).lstrip("\n"), encoding="utf-8")


def _consume(root: Path, source: str, *, stdout: str = "") -> None:
    # Separate the embedding process from the test runner's own capture and hooks.
    # Use a real script and a main guard so spawn can import it without re-entry.
    _write(root, "consumer.py", source)
    environment = dict(os.environ)
    environment.pop("PYTHON_CONTEXT_AWARE_WARNINGS", None)
    completed = subprocess.run(
        [sys.executable, "consumer.py"],
        cwd=root,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert_eq(completed.returncode, 0, msg=completed.stdout + completed.stderr)
    assert_eq(completed.stdout, stdout)
    assert_eq(completed.stderr, "")


@test(mark="slow")
def test_collect_returns_navigation_metadata_and_run_recollects() -> None:
    root = temporary_directory()
    _write(
        root,
        "test_consumer.py",
        """
        import threading
        import warnings
        from pathlib import Path
        from hypothesis import settings, strategies as st
        from snektest import cases, test_hypothesis

        print("off-loop import:", threading.current_thread() is not threading.main_thread())
        warnings.warn("metadata warning", stacklevel=1)

        @cases(mark="fast", mutex="accounts")
        def test_account(name: str) -> None:
            _ = Path("body-started").touch()
            print(f"original: {name}")

        test_account.case("guest :: café", "Ada")
        test_account.case("admin", "Lin")

        @settings(max_examples=1, database=None)
        @test_hypothesis(st.just(1), mark="medium")
        def test_property(value: int) -> None:
            _ = Path("body-started").touch()
        """,
    )
    _consume(
        root,
        """
        import asyncio
        import sys
        from pathlib import Path
        from snektest import (
            CollectedTest, CollectionError, CollectionResult, RunResult,
            assert_eq, assert_false, assert_in, assert_isinstance, assert_raises,
            collect, run,
        )

        async def main() -> None:
            assert_eq(sys.flags.context_aware_warnings, 0)
            path = Path("test_consumer.py")
            absolute = path.resolve()
            guest = f"{absolute}::test_account[guest :: café]"
            admin = f"{absolute}::test_account[admin]"
            prop = f"{absolute}::test_property"

            snapshot = assert_isinstance(await collect(path), CollectionResult)
            assert_eq(snapshot.selectors, (guest, admin, prop))
            assert_eq(snapshot.output, "off-loop import: True\\n")
            assert_eq(len(snapshot.warnings), 1)
            assert_in("UserWarning: metadata warning", snapshot.warnings[0])
            row, _, property_row = snapshot.tests
            _ = assert_isinstance(row, CollectedTest)
            assert_eq((row.selector, row.path, row.function_name), (guest, absolute, "test_account"))
            assert_eq((row.case_id, row.line, row.registration_line), ("guest :: café", 10, 15))
            assert_eq((row.markers, row.ordinal, row.mutex), (("fast",), 0, "accounts"))
            assert_eq((property_row.line, property_row.case_id, property_row.registration_line), (18, None, None))

            filtered = await collect(
                [admin, path, admin], keyword='"guest :: café" or admin or property', mark="fast"
            )
            assert_eq(filtered.selectors, (admin, guest, admin, admin))
            assert_eq(tuple(row.ordinal for row in filtered.tests), (0, 1, 2, 3))
            assert_eq(filtered.output, snapshot.output)
            assert_false(Path("body-started").exists())

            source = path.read_text(encoding="utf-8")
            edited = source.replace("original:", "edited:").replace('"Ada"', '"Grace"')
            _ = path.write_text("\\n" + edited, encoding="utf-8")
            result = assert_isinstance(await run(
                [row.selector, path, row.selector], keyword='"guest :: café" or property', mark="fast"
            ), RunResult)
            assert_eq(result.collection_output, snapshot.output)
            assert_eq(result.passed, 3)
            assert_eq(tuple(item.selector for item in result.test_results), (guest, guest, guest))
            assert_eq(tuple(item.captured_output for item in result.test_results), ("edited: Grace\\n",) * 3)
            assert_eq(sys.flags.context_aware_warnings, 0)

            _ = path.write_text(
                edited.replace('test_account.case("guest :: café", "Grace")\\n', ""),
                encoding="utf-8",
            )
            with assert_raises(CollectionError):
                _ = await run(row.selector, allow_empty=True)

        if __name__ == "__main__":
            asyncio.run(main())
        """,
    )


@test(mark="slow")
def test_public_runner_validates_before_import_and_preserves_diagnostics() -> None:
    root = temporary_directory()
    _write(
        root,
        "test_valid.py",
        """
        from pathlib import Path
        from snektest import test

        Path("imported").touch()

        @test
        def test_valid() -> None:
            Path("ran").touch()
        """,
    )
    _write(
        root,
        "test_broken.py",
        """
        import warnings

        print("broken import output")
        warnings.warn("broken import warning", stacklevel=1)
        raise ValueError("bad import")
        """,
    )
    _consume(
        root,
        """
        import asyncio
        from pathlib import Path
        from snektest import (
            BadRequestError, CollectionError, assert_eq, assert_false, assert_in,
            assert_raises, collect, run,
        )

        async def main() -> None:
            path = Path("test_valid.py")
            for request in (collect, run):
                for invalid in (
                    (), "", "  ", "::test_valid", f"{path}::test_valid[]",
                    Path(f"{path}::test_valid"), [path, "test_missing.py"], [path, 3],
                ):
                    with assert_raises(BadRequestError):
                        _ = await request(invalid, allow_empty=True)
                for options in (
                    {"keyword": "valid and"}, {"mark": "large"},
                    {"backend": "bogus"}, {"backend": "trio"},
                ):
                    with assert_raises(BadRequestError):
                        _ = await request(path, **options)
            for workers in (True, 0, "2"):
                with assert_raises(BadRequestError):
                    _ = await run(path, workers=workers)
            for timeout in (True, 0, -1, float("nan"), float("inf")):
                with assert_raises(BadRequestError):
                    _ = await run(path, timeout=timeout)
            assert_false(Path("imported").exists())

            for request in (collect, run):
                with assert_raises(CollectionError):
                    _ = await request(f"{path}::test_missing", allow_empty=True, keyword="absent")
                with assert_raises(CollectionError):
                    _ = await request(path, keyword="absent")
            assert_eq((await collect(path, keyword="absent", allow_empty=True)).tests, ())
            assert_eq((await run(path, keyword="absent", allow_empty=True)).selected_tests, 0)

            for request, options in ((collect, {}), (run, {}), (run, {"workers": 1})):
                with assert_raises(CollectionError) as caught:
                    _ = await request([path, "test_broken.py"], **options)
                assert_eq(caught.exception.collection_output, "broken import output\\n")
                assert_eq(len(caught.exception.collection_warnings), 1)
                assert_in("broken import warning", caught.exception.collection_warnings[0])
            assert_false(Path("ran").exists())

        if __name__ == "__main__":
            asyncio.run(main())
        """,
    )


@cases(mark="slow")
def test_directory_discovery_rejects_reserved_selector_separator(name: str) -> None:
    if os.name != "posix":
        skip("Requires POSIX paths containing '::'")
    root = temporary_directory()
    (root / name).parent.mkdir(parents=True, exist_ok=True)
    _write(
        root,
        name,
        """
        from pathlib import Path
        from snektest import test

        Path("bad-file-imported").touch()

        @test
        def test_bad_path() -> None:
            Path("body-started").touch()
        """,
    )
    _write(
        root,
        "test_a_valid.py",
        """
        from pathlib import Path
        from snektest import test

        @test
        def test_valid() -> None:
            Path("body-started").touch()
        """,
    )
    _consume(
        root,
        f"""
        import asyncio
        from snektest import CollectionError, assert_in, assert_raises, collect, run

        async def main() -> None:
            for request, options in ((collect, {{}}), (run, {{}}), (run, {{"workers": 1}})):
                with assert_raises(CollectionError, match="reserved '::'") as caught:
                    _ = await request(".", allow_empty=True, **options)
                assert_in({name!r}, str(caught.exception))

        if __name__ == "__main__":
            asyncio.run(main())
        """,
    )
    for options in (
        ("--collect-only",),
        ("--allow-empty",),
        ("--allow-empty", "-n", "1"),
    ):
        completed = subprocess.run(
            [sys.executable, "-m", "snektest", *options, "."],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        output = completed.stdout + completed.stderr
        assert_eq(completed.returncode, 2, msg=output)
        assert_in(name, output)
        assert_in("reserved '::'", output)
    assert_false((root / "bad-file-imported").exists())
    assert_false((root / "body-started").exists())


test_directory_discovery_rejects_reserved_selector_separator.case(
    "directory", "nested::directory/test_uri.py"
)
test_directory_discovery_rejects_reserved_selector_separator.case(
    "filename", "test_bad::file.py"
)


@test(mark="slow")
def test_directory_discovery_ignores_reserved_separator_on_ignored_files() -> None:
    if os.name != "posix":
        skip("Requires POSIX paths containing '::'")
    root = temporary_directory()
    _ = subprocess.run(
        ["git", "init", "--quiet", str(root)],
        capture_output=True,
        check=True,
        timeout=30,
    )
    _write(root, ".gitignore", "test_ignored::file.py\n")
    _write(root, "test_ignored::file.py", "raise RuntimeError('ignored file imported')")
    _consume(
        root,
        """
        import asyncio
        from snektest import assert_eq, collect

        async def main() -> None:
            assert_eq((await collect(".", allow_empty=True)).selectors, ())

        if __name__ == "__main__":
            asyncio.run(main())
        """,
    )


@test(mark="slow")
def test_discovery_selector_retains_alias_across_working_directories() -> None:
    root = temporary_directory()
    payload = "payload::source.py" if os.name == "posix" else "payload.py"
    _write(
        root,
        payload,
        """
        from snektest import test

        print("alias import")

        @test
        def test_link() -> None:
            print("alias body")
        """,
    )
    try:
        (root / "test_alias.py").symlink_to(root / payload)
    except OSError as error:
        skip(f"Symlink creation unavailable: {error}")
    (root / "elsewhere").mkdir()
    _write(
        root,
        "pyproject.toml",
        """
        [tool.snektest]
        mark = "slow"
        backend = "trio"
        capture_output = false
        junit_output = "unexpected.xml"
        """,
    )
    _consume(
        root,
        f"""
        import asyncio
        import os
        from pathlib import Path
        from snektest import assert_eq, assert_false, collect, run

        async def main() -> None:
            origin = Path.cwd()
            snapshot = await collect(".")
            assert_eq(snapshot.output, "alias import\\n")
            (row,) = snapshot.tests
            assert_eq(row.path, origin / {payload!r})
            assert_eq(row.selector, f"{{origin / 'test_alias.py'}}::test_link")
            os.chdir("elsewhere")
            for workers in (None, 1):
                result = await run(row.selector, workers=workers)
                assert_eq(result.passed, 1)
                (completed,) = result.test_results
                assert_eq(completed.selector, row.selector)
                assert_eq(completed.captured_output, "alias body\\n")
            assert_false((origin / "unexpected.xml").exists())
            assert_false(Path("unexpected.xml").exists())

            uncaptured = await collect(row.selector, capture_output=False)
            assert_eq(uncaptured.output, "")
            result = await run(row.selector, capture_output=False)
            assert_eq(result.collection_output, "")
            assert_eq(result.test_results[0].captured_output, "")

        if __name__ == "__main__":
            asyncio.run(main())
        """,
        stdout="alias import\nalias import\nalias body\n",
    )


@cases(mark="slow")
def test_public_run_reports_actionable_occurrences(
    backend: Literal["asyncio", "trio"],
) -> None:
    root = temporary_directory()
    entrypoint = "main()" if backend == "asyncio" else "main"
    _write(
        root,
        "test_outcomes.py",
        f"""
        from {backend} import sleep
        from collections.abc import Generator
        from os import getpid
        from pathlib import Path
        from snektest import assert_eq, fixture, skip, test

        @fixture
        def broken_close() -> Generator[None]:
            yield
            raise ValueError("function teardown")

        @fixture(scope="session")
        def broken_session() -> Generator[None]:
            yield
            raise ValueError("session teardown")

        @fixture(scope="run")
        def broken_run() -> Generator[int]:
            yield 1
            raise ValueError("run teardown")

        @test(xfail="known defect")
        def test_xfail() -> None:
            assert_eq(1, 2)

        @test
        def test_skip() -> None:
            skip("not applicable")

        @test
        def test_cleanup() -> None:
            broken_close()
            broken_close()

        @test
        def test_failure() -> None:
            Path("after-cleanup-started").touch()
            assert_eq(1, 2)

        @test
        def test_error() -> None:
            raise RuntimeError("broken service") from ValueError("bad response")

        @test(xfail="stale expectation")
        def test_xpass() -> None:
            pass

        @test
        def test_global_cleanup() -> None:
            broken_session()
            _ = broken_run()

        @test
        async def test_native() -> None:
            await sleep(0)
            print(getpid())
        """,
    )
    _consume(
        root,
        f"""
        import {backend} as engine
        from os import getpid
        from pathlib import Path
        from snektest import (
            ExceptionDiagnostic, TestResult, assert_eq, assert_false,
            assert_isinstance, assert_is_not_none, collect, run,
        )

        async def main() -> None:
            path = Path("test_outcomes.py").resolve()
            snapshot = await collect(path, backend={backend!r})
            assert_eq(snapshot.tests[0].expected_failure_reason, "known defect")
            targets = (*snapshot.selectors[:6], snapshot.selectors[3], *snapshot.selectors[6:])
            statuses = (
                "expected_failure", "skipped", "passed", "failed", "error",
                "unexpected_pass", "failed", "passed", "passed",
            )
            diagnostics = (
                "AssertionFailure", None, None, "AssertionFailure", "RuntimeError",
                None, "AssertionFailure", None, None,
            )
            actionable = tuple(targets[index] for index in (2, 3, 4, 5, 6))
            marker = Path("after-cleanup-started")
            for workers in (None, 2):
                summary = await run(targets, backend={backend!r}, workers=workers)
                assert_eq(summary.exit_code, 1)
                assert_eq(tuple(item.selector for item in summary.test_results), targets)
                assert_eq(tuple(item.ordinal for item in summary.test_results), tuple(range(9)))
                assert_eq(tuple(item.status for item in summary.test_results), statuses)
                assert_eq(tuple(
                    item.exception.type_name if item.exception else None
                    for item in summary.test_results
                ), diagnostics)
                error = assert_isinstance(summary.test_results[4], TestResult)
                diagnostic = assert_isinstance(error.exception, ExceptionDiagnostic)
                assert_eq(diagnostic.message, "broken service")
                assert_eq(assert_is_not_none(diagnostic.cause).message, "bad response")
                assert_eq(summary.fixture_teardown_failed, 2)
                assert_eq(summary.session_teardown_failed, 1)
                assert_eq(summary.run_teardown_failed, 1)
                assert_eq(summary.rerun_selectors, actionable)
                pid = int(summary.test_results[-1].captured_output)
                assert_eq(pid == getpid(), workers is None)

                marker.unlink()
                stopped = await run(targets, backend={backend!r}, workers=workers, fail_fast=True)
                assert_eq(stopped.stopped_early, True)
                assert_eq(stopped.selected_tests, len(targets))
                assert_eq(tuple(item.selector for item in stopped.test_results), targets[:3])
                assert_eq(stopped.rerun_selectors, (targets[2],))
                assert_false(marker.exists())

            global_only = await run(targets[-2], backend={backend!r})
            assert_eq(global_only.exit_code, 1)
            assert_eq(global_only.rerun_selectors, ())

        if __name__ == "__main__":
            engine.run({entrypoint})
        """,
    )


test_public_run_reports_actionable_occurrences.case("asyncio", "asyncio")
test_public_run_reports_actionable_occurrences.case("trio", "trio")


@test(mark="slow")
def test_nested_collection_preserves_outer_package_and_releases_imports() -> None:
    root = temporary_directory()
    pkg = root / "pkg"
    pkg.mkdir()
    _write(pkg, "__init__.py", "")
    _write(pkg, "helper.py", "class Marker: pass")
    _write(pkg, "test_bad.py", 'from . import helper\nraise ValueError("bad import")')
    _write(
        pkg,
        "test_outer.py",
        """
        import pickle
        import sys
        from snektest import assert_is, assert_eq, collect, fixture, run, test
        from .helper import Marker

        @fixture(scope='run')
        def marker():
            yield Marker()

        @test
        async def test_outer():
            original = sys.modules[__name__]
            selection = await collect(__file__)
            assert_is(sys.modules[__name__], original)
            nested = await run(selection.selectors[1])
            assert_eq(nested.exit_code, 0)
            assert_is(sys.modules[__name__], original)
            assert_is(type(pickle.loads(pickle.dumps(Marker()))), Marker)
            assert_is(type(marker()), Marker)

        @test
        def test_inner():
            assert_is(sys.modules[__name__].Marker, Marker)
        """,
    )
    _consume(
        root,
        """
        import asyncio
        import sys
        from snektest import CollectionError, assert_eq, assert_raises, collect, run

        from snektest.decorators import get_run_fixture_catalog

        def namespaces():
            return [n for n in sys.modules if n.startswith('_snektest_collection_')]

        async def main():
            result = await run('pkg/test_outer.py::test_outer')
            assert_eq(result.exit_code, 0, msg=str(result.test_results))
            assert_eq(namespaces(), [])
            with assert_raises(CollectionError, match='bad import'):
                await run('pkg/test_bad.py')
            assert_eq(namespaces(), [])
            snapshot = await collect('pkg/test_outer.py')
            assert_eq(len(snapshot.tests), 2)
            assert_eq(namespaces(), [])
            assert_eq(get_run_fixture_catalog(), {})

        asyncio.run(main())
        """,
    )


@test(mark="slow")
def test_same_stem_module_does_not_replace_package_in_either_order() -> None:
    root = temporary_directory()
    pkg = root / "pkg"
    child = pkg / "test_item"
    child.mkdir(parents=True)
    _write(pkg, "__init__.py", "")
    _write(child, "__init__.py", "LABEL = 'package'")
    _write(child, "helper.py", "VALUE = 42")
    _write(pkg, "helper.py", "VALUE = 7")
    _write(
        pkg,
        "test_item.py",
        """
        from .helper import VALUE
        from snektest import test, assert_eq

        @test
        def test_file():
            from .test_item import LABEL
            assert_eq(LABEL, 'package')
            assert_eq(VALUE, 7)
        """,
    )
    _write(
        child,
        "test_child.py",
        """
        from .helper import VALUE
        from snektest import test, assert_eq

        @test
        def test_child():
            from ..test_item import LABEL
            assert_eq(LABEL, 'package')
            assert_eq(VALUE, 42)
        """,
    )
    _consume(
        root,
        """
        import asyncio
        from snektest import assert_eq, collect, run

        async def main():
            snapshot = await collect('pkg')
            assert_eq([t.function_name for t in snapshot.tests], ['test_file', 'test_child'])
            result = await run(snapshot.selectors[::-1])
            assert_eq(result.passed, 2)
            workers = await run('pkg', workers=1)
            assert_eq(workers.passed, 2)

        if __name__ == '__main__':
            asyncio.run(main())
        """,
    )


@test(mark="medium")
async def test_collection_rejects_names_that_cannot_form_selectors() -> None:
    root = temporary_directory()
    for declaration in (
        "example = test(lambda: None)",
        'example = cases(lambda n: None)\nexample.case("a", 1)',
        'def example(): pass\nexample.__name__ = "not-valid"\ntest(example)',
    ):
        _write(root, "test_name.py", "from snektest import cases, test\n" + declaration)
        with assert_raises(CollectionError, match="identifier"):
            _ = await collect(root, allow_empty=True)


@test(mark="slow")
def test_cancelled_runner_releases_modules_after_import_thread_finishes() -> None:
    root = temporary_directory()
    _write(
        root,
        "test_wait.py",
        """
        import sys
        from __main__ import started, release, completed
        from snektest import test

        started.set()
        if release.wait(10) and __name__ in sys.modules:
            completed.set()

        @test
        def test_never():
            raise AssertionError('cancelled')
        """,
    )
    _consume(
        root,
        """
        import asyncio
        import sys
        import threading
        from snektest import assert_eq, assert_raises, run

        started = threading.Event()
        release = threading.Event()
        completed = threading.Event()

        async def main():
            task = asyncio.create_task(run('test_wait.py', capture_output=False))
            try:
                assert_eq(await asyncio.to_thread(started.wait, 10), True)
                task.cancel()
                with assert_raises(asyncio.CancelledError):
                    await task
            finally:
                release.set()

        # asyncio.run joins the default executor, including the late import.
        asyncio.run(main())
        assert_eq(completed.is_set(), True)
        assert_eq([n for n in sys.modules if n.startswith('_snektest_collection_')], [])
        """,
    )

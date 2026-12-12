"""Asyncio leak metadata survives the real reporters and worker transport."""

import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from textwrap import dedent
from xml.etree import ElementTree

from snektest import (
    assert_eq,
    assert_in,
    assert_is_not_none,
    assert_not_in,
    cases,
    test,
)
from testutils.helpers import create_test_file, run_test_subprocess

_SOURCE = dedent(r"""
    import asyncio
    from collections.abc import AsyncGenerator

    from snektest import fixture, test

    async def consume() -> None:
        try:
            await asyncio.Event().wait()
        finally:
            task = asyncio.current_task()
            if task is not None:
                task.set_name("too-late")

    @fixture(scope="session")
    async def outbox() -> AsyncGenerator[None]:
        asyncio.create_task(consume(), name="outbox:live-service")
        yield

    @test
    async def test_preview() -> None:
        asyncio.create_task(consume(), name="outbox:preview\n\x1b")
        await asyncio.sleep(0)

    @test
    async def test_live() -> None:
        await outbox()
""")


_FAILING_SOURCE = dedent("""\
    import asyncio

    from snektest import AssertionFailure, assert_eq, test

    async def consume() -> None:
        await asyncio.Event().wait()

    @test
    async def test_assertion() -> None:
        value = 17
        asyncio.create_task(consume(), name="assertion-child")
        try:
            assert_eq(value, 2)
        except AssertionFailure as error:
            error.add_note("original assertion note")
            raise

    @test
    async def test_error() -> None:
        asyncio.create_task(consume(), name="error-child")
        error = RuntimeError("original error message")
        error.add_note("original error note")
        raise error
""")


def _line_of(source: str, fragment: str) -> int:
    return next(i for i, line in enumerate(source.splitlines(), 1) if fragment in line)


@cases(mark="slow")
def test_leak_notes_in_all_reporters(workers: tuple[str, ...]) -> None:
    with TemporaryDirectory() as temporary:
        root = Path(temporary).resolve()
        test_file = create_test_file(root, _SOURCE, name="test_outbox.py")
        junit = root / "junit.xml"
        result = run_test_subprocess(
            test_file, *workers, "--junit-output", str(junit), timeout=20
        )
        console = subprocess.run(
            [sys.executable, "-m", "snektest", *workers, str(test_file)],
            capture_output=True,
            text=True,
            check=False,
            timeout=20,
        )
        xml = junit.read_text(encoding="utf-8")

    assert_eq(console.returncode, 1, msg=console.stdout + console.stderr)
    assert_eq(result["returncode"], 1, msg=result["stdout"] + result["stderr"])
    assert_eq(result["schema_version"], 1)
    assert_eq(result["failed"], 1)
    assert_eq(result["passed"], 1)
    assert_eq(result["session_teardown_failed"], 1)
    preview = result["tests"][0]["exception"]
    service = result["session_teardown_failures"][0]["exception"]
    assert_eq(preview["message"], "async test leaked 1 pending task")
    assert_eq(service["message"], "fixture outbox leaked 1 pending task")
    for exception, name, source in (
        (preview, r"outbox:preview\u000a\u001b", 'name="outbox:preview'),
        (service, "outbox:live-service", 'name="outbox:live-service'),
    ):
        expected = (
            f"Leaked asyncio task {name} (consume); "
            f"coroutine created at {test_file}:{_line_of(_SOURCE, source)}"
        )
        assert_eq(exception["notes"], [expected])
        assert_in(expected, console.stdout)
        assert_in(expected, xml)


test_leak_notes_in_all_reporters.case("local", ())
test_leak_notes_in_all_reporters.case("worker", ("--workers", "1"))


@cases(mark="slow")
def test_body_failure_keeps_original_exception_and_reports_leak(
    workers: tuple[str, ...],
) -> None:
    with TemporaryDirectory() as temporary:
        root = Path(temporary).resolve()
        test_file = create_test_file(root, _FAILING_SOURCE)
        junit = root / "junit.xml"
        result = run_test_subprocess(
            test_file, *workers, "--junit-output", str(junit), timeout=20
        )
        console = subprocess.run(
            [sys.executable, "-m", "snektest", *workers, str(test_file)],
            capture_output=True,
            text=True,
            check=False,
            timeout=20,
        )
        suite = ElementTree.fromstring(junit.read_text(encoding="utf-8"))  # noqa: S314

    assert_eq(console.returncode, 1, msg=console.stdout + console.stderr)
    assert_eq(result["returncode"], 1, msg=result["stdout"] + result["stderr"])
    assert_eq(result["schema_version"], 1)
    assert_eq((result["failed"], result["errors"], len(result["tests"])), (1, 1, 2))
    assert_eq((suite.attrib["failures"], suite.attrib["errors"]), ("1", "1"))
    for index, (outcome, status, tag, exception_type, message) in enumerate(
        (
            ("assertion", "failed", "failure", "AssertionFailure", "17 != 2"),
            ("error", "error", "error", "RuntimeError", "original error message"),
        )
    ):
        entry = result["tests"][index]
        exception = entry["exception"]
        original_note = f"original {outcome} note"
        leak_count = "async test leaked 1 pending task"
        child = f"{outcome}-child"
        location = _line_of(_FAILING_SOURCE, f'name="{child}"')
        leak_detail = (
            f"Leaked asyncio task {child} (consume); "
            f"coroutine created at {test_file}:{location}"
        )
        assert_eq(entry["status"], status)
        assert_eq((exception["type"], exception["message"]), (exception_type, message))
        assert_eq(exception["traceback"][-1]["function"], f"test_{outcome}")
        assert_eq(exception["notes"], [original_note, leak_count, leak_detail])
        node = assert_is_not_none(suite.findall("testcase")[index].find(tag))
        assert_eq(
            (node.attrib["type"], node.attrib["message"]), (exception_type, message)
        )
        for report in (console.stdout, assert_is_not_none(node.text)):
            for detail in (message, original_note, leak_count, leak_detail):
                assert_in(detail, report)


test_body_failure_keeps_original_exception_and_reports_leak.case("local", ())
test_body_failure_keeps_original_exception_and_reports_leak.case(
    "worker", ("--workers", "1")
)


@test(mark="slow")
def test_pdb_keeps_original_frame_when_body_failure_also_leaks() -> None:
    with TemporaryDirectory() as temporary:
        test_file = create_test_file(Path(temporary), _FAILING_SOURCE)
        completed = subprocess.run(
            [sys.executable, "-m", "snektest", "--pdb", f"{test_file}::test_assertion"],
            input="p value\nc\n",
            capture_output=True,
            text=True,
            check=False,
            timeout=20,
        )
    output = completed.stdout + completed.stderr
    assert_eq(completed.returncode, 1, msg=output)
    assert_in("-> assert_eq(value, 2)", output)
    assert_in("(Pdb) 17", output)
    assert_in("async test leaked 1 pending task", output)


@test(mark="slow")
def test_unavailable_task_metadata_does_not_prevent_cleanup() -> None:
    source = dedent("""\
        import asyncio
        import sys

        from snektest import assert_eq, test

        events = []

        class UntrustedName(str):
            def __len__(self):
                events.append("called custom code-name getter")
                return super().__len__()

        async def consume() -> None:
            try:
                await asyncio.Event().wait()
            finally:
                events.append("cancelled")

        @test
        async def test_leak() -> None:
            def deny_coroutine_frame(event, args):
                if event == "object.__getattr__" and args[1] == "cr_frame":
                    events.append("frame access denied")
                    raise PermissionError("coroutine frames are private")

            sys.addaudithook(deny_coroutine_frame)
            sys.set_coroutine_origin_tracking_depth(0)
            consume.__code__ = consume.__code__.replace(
                co_qualname=UntrustedName("custom code name")
            )
            asyncio.create_task(consume(), name="private-child")
            await asyncio.sleep(0)

        @test
        def test_cleanup_ran() -> None:
            assert_eq(events, ["frame access denied", "cancelled"])
    """)
    with TemporaryDirectory() as temporary:
        test_file = create_test_file(Path(temporary), source)
        result = run_test_subprocess(test_file, timeout=20)
    assert_eq(result["returncode"], 1, msg=result["stdout"] + result["stderr"])
    assert_eq(result["kind"], "test_run", msg=result["stdout"] + result["stderr"])
    assert_eq((result["failed"], result["passed"]), (1, 1))
    exception = result["tests"][0]["exception"]
    assert_eq(exception["message"], "async test leaked 1 pending task")
    assert_in("Leaked asyncio task private-child", "\n".join(exception["notes"]))


@test(mark="slow")
def test_embedded_asyncio_reports_suspension_without_changing_origin_depth() -> None:
    source = dedent("""\
        import asyncio
        import sys
        from snektest import assert_eq, test

        async def consume() -> None:
            await asyncio.Event().wait()

        @test
        async def test_consumer() -> None:
            assert_eq(sys.get_coroutine_origin_tracking_depth(), 0)
            for i in range(10):
                asyncio.create_task(consume(), name=f"consumer:{i}")
            await asyncio.sleep(0)
    """)
    script = dedent("""\
        import asyncio
        import sys
        from snektest import assert_eq
        from snektest.cli import main_inner

        sys.set_coroutine_origin_tracking_depth(0)
        with asyncio.Runner(debug=False) as runner:
            code = main_inner(async_runner=runner.run, argv=["--json-output", sys.argv[1]])
        assert_eq(sys.get_coroutine_origin_tracking_depth(), 0)
        sys.exit(code)
    """)
    with TemporaryDirectory() as temporary:
        test_file = create_test_file(Path(temporary), source)
        result = subprocess.run(
            [sys.executable, "-c", script, str(test_file)],
            capture_output=True,
            text=True,
            check=False,
            timeout=20,
        )
    assert_eq(result.returncode, 1, msg=result.stdout + result.stderr)
    assert_in("async test leaked 10 pending tasks", result.stdout)
    suspended = f"{test_file.name}:{_line_of(source, 'await asyncio.Event')}"
    assert_eq(result.stdout.count("coroutine suspended at "), 8)
    assert_eq(result.stdout.count(suspended), 8)
    assert_in("Additional leaked task details omitted (2)", result.stdout)
    assert_not_in("coroutine created at", result.stdout)

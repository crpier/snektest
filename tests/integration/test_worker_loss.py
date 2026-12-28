"""Exercise real process exits and child error transport through CLI JSON."""

from textwrap import dedent

from snektest import assert_eq, assert_in, cases, test
from testutils.fixtures import tmp_dir_fixture
from testutils.helpers import create_test_file, run_test_subprocess


@cases(mark="slow")
def test_publication_loss(crash_worker: int, expected_passes: int) -> None:
    directory = tmp_dir_fixture()
    source = create_test_file(
        directory,
        dedent(f"""\
        import os
        from multiprocessing import current_process
        from pathlib import Path
        from snektest import fixture, test

        def decode():
            if current_process().name.endswith("worker-{crash_worker}"):
                os._exit(13)
            return "ready"

        class Descriptor:
            def __reduce__(self):
                return decode, ()

        @fixture(scope="run")
        def shared():
            print("setup")
            yield Descriptor()
            print("cleanup")

        @test(mutex="serial")
        def test_trigger():
            assert shared() == "ready"

        @test(mutex="serial")
        def test_pending():
            assert shared() == "ready"
            Path(__file__).with_suffix(".done").touch()
    """),
    )
    report = run_test_subprocess(source, "-n", str(crash_worker), timeout=15)
    assert_eq(report["kind"], "test_run", msg=report["stdout"])
    assert_eq(report["returncode"], 1)
    assert_eq(report["passed"], expected_passes)
    failure = (
        report["tests"][0]
        if crash_worker == 1
        else report["session_teardown_failures"][0]
    )
    assert_in("13", failure["exception"]["message"])
    assert_eq(source.with_suffix(".done").exists(), True)
    assert_eq(report["run_teardown_output"], "setup\ncleanup\n")


test_publication_loss.case("reserved", 1, 1)
test_publication_loss.case("idle", 2, 2)


@test(mark="slow")
def test_worker_request_stops_dispatch_after_cleanup() -> None:
    directory = tmp_dir_fixture()
    source = create_test_file(
        directory,
        dedent("""\
        from pathlib import Path
        from snektest import BadRequestError, fixture, test

        def record(event):
            with Path(__file__).with_suffix(".events").open("a") as log:
                print(event, file=log)

        @fixture(scope="run")
        def shared():
            yield 1
            record("run")

        @fixture(scope="session")
        def local():
            yield shared()
            record("session")

        @test
        def test_bad():
            local()
            raise BadRequestError("invalid request")

        @test
        def test_after():
            record("unexpected")
    """),
    )
    report = run_test_subprocess(source, "-n", "1", timeout=15)
    assert_eq(report["returncode"], 2, msg=report["stdout"])
    assert_eq(report["error"]["category"], "configuration")
    assert_eq(report["error"]["message"], "invalid request")
    assert_eq(report["uncaptured_output"], "")
    assert_eq(source.with_suffix(".events").read_text(), "session\nrun\n")


@cases(mark="slow")
def test_shutdown_loss(scope: str, action: str, detail: str) -> None:
    source = create_test_file(
        tmp_dir_fixture(),
        dedent(f"""\
        import os
        from pathlib import Path
        from snektest import fixture, test

        @fixture(scope="run")
        def shared():
            yield 1
            Path(__file__).with_suffix(".done").touch()
            if {scope!r} == "run":
                {action}

        @fixture(scope="session")
        def local():
            yield shared()
            if {scope!r} == "session":
                {action}

        @test
        def test_pass():
            assert local() == 1
    """),
    )
    report = run_test_subprocess(source, "-n", "1", timeout=15)
    assert_eq(report["kind"], "test_run", msg=report["stdout"])
    assert_eq(report["returncode"], 1)
    assert_eq(report["passed"], 1)
    failure = report[f"{scope}_teardown_failures"][0]["exception"]
    assert_in(detail, f"{failure['type']}: {failure['message']}")
    assert_eq(source.with_suffix(".done").exists(), True)


test_shutdown_loss.case("host-lost", "run", "os._exit(17)", "17")
test_shutdown_loss.case("lost", "session", "os._exit(19)", "19")
test_shutdown_loss.case("exit", "session", "raise SystemExit(9)", "SystemExit: 9")
test_shutdown_loss.case(
    "interrupt", "run", "raise KeyboardInterrupt", "KeyboardInterrupt"
)

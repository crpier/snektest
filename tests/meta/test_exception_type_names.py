"""Exception type metadata must survive snapshots and worker transport."""

lazy from textwrap import dedent

lazy from snektest import assert_eq, assert_in, cases
lazy from testutils.fixtures import tmp_dir_fixture
lazy from testutils.helpers import create_test_file, run_test_subprocess


@cases(mark="slow")
def test_blocked_exception_metadata_does_not_replace_errors(*, worker: bool) -> None:
    path = create_test_file(
        tmp_dir_fixture(),
        dedent("""
        from threading import Thread
        from snektest import assert_raises, fixture, test

        class Block(type):
            def __getattribute__(cls, name):
                if name in ("__module__", "__name__", "__qualname__"):
                    raise RuntimeError("blocked")
                return super().__getattribute__(name)

        class BlockedError(Exception, metaclass=Block):
            pass

        class BrokenFormatter(Exception):
            def __str__(self):
                raise BlockedError("formatter")

        @test(xfail="errors still count")
        def original():
            raise BlockedError("original message")

        @test
        def broken():
            raise BrokenFormatter()

        @test
        def wrong_kind():
            with assert_raises(BlockedError):
                raise ValueError()

        @test
        def thread_failure():
            def work():
                raise BlockedError("background")
            thread = Thread(target=work)
            thread.start()
            thread.join()

        @fixture(scope="run")
        def service():
            raise BlockedError("unavailable")
            yield None

        @test
        def setup_failure():
            service()

        @test
        def later():
            pass
    """),
    )
    arguments = ["--workers", "1"] if worker else []
    result = run_test_subprocess(path, "--no-cache", *arguments)
    assert_eq(result["returncode"], 1)
    assert_eq(result["errors"], 4)
    assert_eq(result["failed"], 1)
    assert_eq(result["passed"], 1)
    original, broken, wrong_kind, thread, setup, _ = result["tests"]
    assert_eq(original["exception"]["type"], "BlockedError")
    assert_eq(original["exception"]["message"], "original message")
    assert_eq(broken["exception"]["message"], "<str failed: BlockedError>")
    assert_in("BlockedError: background", thread["exception"]["message"])
    assert_in("BlockedError: unavailable", setup["exception"]["message"])
    assert_in(
        "Expected to raise BlockedError but raised ValueError",
        wrong_kind["exception"]["message"],
    )


test_blocked_exception_metadata_does_not_replace_errors.case("local", worker=False)
test_blocked_exception_metadata_does_not_replace_errors.case("worker", worker=True)

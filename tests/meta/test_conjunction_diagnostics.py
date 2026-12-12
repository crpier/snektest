"""Conjunction diagnostics through the public runner and real source loader."""

from textwrap import dedent

from snektest import assert_eq, assert_in, assert_not_in, cases, test
from testutils.fixtures import tmp_dir_fixture
from testutils.helpers import create_test_file, run_test_subprocess


@cases(mark="slow")
def test_first_false_clause(args: tuple[str, ...]) -> None:
    path = create_test_file(
        tmp_dir_fixture(),
        dedent("""
        from types import SimpleNamespace

        from snektest import test

        @test
        def checkout():
            quote = SimpleNamespace(merchandise_cents=4500, shipping_cents=0)
            expected_merchandise_cents = 4500
            expected_shipping_cents = 695
            assert (
                quote.merchandise_cents == expected_merchandise_cents
                and quote.shipping_cents == expected_shipping_cents
                and quote.total_cents == 5195
            ), "coupon crosses free shipping threshold"
        """),
    )
    result = run_test_subprocess(path, *args, timeout=20)
    assert_eq(result["returncode"], 1, msg=result["stdout"])
    assert_eq(result["schema_version"], 1)
    assert_eq(result["failed"], 1)
    failure = result["tests"][0]["exception"]
    assert_eq(failure["traceback"][-1]["line"], 11)
    assert_in("coupon crosses free shipping threshold", failure["message"])
    assert_in(
        "Failed clause: quote.shipping_cents == expected_shipping_cents",
        failure["message"],
    )
    assert_in("0 != 695", failure["message"])
    assert_in("In assertion: assert quote.merchandise_cents", failure["message"])


@cases(mark="slow")
def test_conjunction_evaluation_and_cleanup(args: tuple[str, ...]) -> None:
    path = create_test_file(
        tmp_dir_fixture(),
        dedent("""
        import asyncio
        import weakref
        from snektest import AssertionFailure, assert_eq, assert_is_none, assert_raises, test

        @test
        async def evaluation():
            calls = []
            refs = []

            def record(value):
                calls.append(value)
                return value

            class Truth:
                def __bool__(self):
                    return record(True)

            class Temporary:
                def __eq__(self, value):
                    record("eq")
                    return Truth()

                def __ne__(self, value):
                    raise RuntimeError("wrong operator")

                def __lt__(self, value):
                    record("lt")
                    return Truth()

                def __repr__(self):
                    raise RuntimeError("unexpected repr")

            def temporary():
                item = Temporary()
                refs.append(weakref.ref(item))
                return item

            async def right():
                await asyncio.sleep(0)
                assert_is_none(refs[-1]())
                return record(3)

            assert temporary() == 0 and (n := await right()) == 3, record("unused")
            assert_eq(n, 3)
            with assert_raises(AssertionFailure, match="Comparison failed: 3 < 1"):
                assert True and temporary() < record(3) < 1 and record("skipped"), record("context")
            assert_is_none(refs[-1]())
            with assert_raises(AssertionFailure, match="Failed clause: temporary"):
                assert True and temporary() is None
            assert_is_none(refs[-1]())
            with assert_raises(ZeroDivisionError):
                assert True and temporary() == 1 / 0
            assert_is_none(refs[-1]())
            with assert_raises(ZeroDivisionError):
                assert True and temporary() is None, 1 / 0
            assert_is_none(refs[-1]())
            assert_eq(calls, ["eq", True, 3, 3, "lt", True, "context"])

        @test
        async def cancelled_operand():
            class Temporary:
                pass

            refs = []
            entered = asyncio.Event()

            def temporary():
                item = Temporary()
                refs.append(weakref.ref(item))
                return item

            async def blocked():
                entered.set()
                await asyncio.Future()

            async def check():
                try:
                    assert True and temporary() == await blocked()
                finally:
                    assert_is_none(refs[-1]())

            task = asyncio.create_task(check())
            await entered.wait()
            task.cancel()
            with assert_raises(asyncio.CancelledError):
                await task
        """),
    )
    result = run_test_subprocess(path, *args, timeout=20)
    assert_eq(result["returncode"], 0, msg=result["stdout"])
    assert_eq(result["passed"], 2)


for _mode, _arguments in (("local", ()), ("worker", ("-n", "1"))):
    test_first_false_clause.case(_mode, _arguments)
    test_conjunction_evaluation_and_cleanup.case(_mode, _arguments)


@test(mark="slow")
def test_conjunction_source_caps_and_fallback() -> None:
    path = tmp_dir_fixture() / "test_clauses.py"
    source = dedent("""
        # coding: latin-1
        from snektest import test

        @test
        def capped():
            café = 0
            assert bool("LONG") and café == 695

        @test
        def too_many_checks():
            assert True and True and True and True and True and True and True and True and 0 == 695

        @test
        def disjunction():
            assert 0 == 1 or 2 == 3
        """).replace("LONG", "ü" * 1000)
    _ = path.write_bytes(source.encode("latin-1"))
    result = run_test_subprocess(path, timeout=20)
    assert_eq(result["failed"], 3, msg=result["stdout"])
    bounded, over_budget, disjunction = (
        case["exception"]["message"] for case in result["tests"]
    )
    assert_in("Failed clause: café == 695\n0 != 695", bounded)
    assert_in('In assertion: assert bool("', bounded)
    assert_in("...", bounded)
    assert_not_in("ü" * 401, bounded)
    assert_in("assert True and True", over_budget)
    assert_not_in("Failed clause", over_budget)
    assert_eq(disjunction, "assert 0 == 1 or 2 == 3")

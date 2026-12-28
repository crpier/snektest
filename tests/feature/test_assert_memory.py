"""Behavior of the `assert_memory` context-manager assertion.

Allocations are kept large (hundreds of KB to ~1MB) so budgets dominate
allocator/GC noise and the leak-vs-flat verdicts stay deterministic.
"""

import asyncio
from threading import Event, Thread

from snektest import (
    assert_eq,
    assert_false,
    assert_ge,
    assert_in,
    assert_is_not_none,
    assert_lt,
    assert_memory,
    assert_raises,
    assert_true,
    cases,
    test,
)
from snektest.models import AssertionFailure, BadRequestError

_MB = 1024 * 1024
_MAX_MEMORY_ROUNDS = 1000


@test(mark="fast")
async def test_peak_under_budget_passes() -> None:
    """A transient 1MB allocation stays under a generous peak budget."""
    with assert_memory(peak_below=8 * _MB) as measurement:
        payload = bytearray(_MB)
        del payload
    assert_lt(measurement.peak_bytes, 8 * _MB)


@test(mark="fast")
async def test_peak_over_budget_fails() -> None:
    """A 1MB allocation blows a 64KB peak budget on exit."""
    with (
        assert_raises(AssertionFailure) as failure,
        assert_memory(peak_below=64 * 1024),
    ):
        _payload = bytearray(_MB)

    assert_ge(failure.exception.actual, _MB)
    assert_lt(failure.exception.expected, _MB)


@test(mark="fast")
async def test_monotonic_growth_fails_slope_budget() -> None:
    """Retaining ~200KB each round produces a slope well past the budget."""
    with (
        assert_raises(AssertionFailure),
        assert_memory(slope_below=1024, rounds=15) as measurement,
    ):
        _retained = [bytearray(200 * 1024) for _ in measurement.rounds]


@test(mark="fast")
async def test_flat_usage_passes_slope_budget() -> None:
    """Re-using a single buffer each round keeps growth near zero."""
    scratch: list[bytearray] = []
    with assert_memory(slope_below=100 * 1024, rounds=15) as measurement:
        for _ in measurement.rounds:
            scratch.clear()
            scratch.append(bytearray(50 * 1024))
    assert_lt(measurement.growth_slope, 100 * 1024)


@test(mark="fast")
async def test_leak_does_not_inflate_per_round_peak() -> None:
    """A leak retained across rounds must not inflate the per-round peak.

    Each round appends 128KB to a list held for the whole block; peak is reset
    per round, so the reported peak is one round's allocation (~128KB), well
    under a 300KB budget, even though 12 rounds retain ~1.5MB in total.
    """
    with assert_memory(peak_below=300 * 1024, rounds=12) as measurement:
        _leaked = [bytearray(128 * 1024) for _ in measurement.rounds]
    assert_lt(measurement.peak_bytes, 300 * 1024)


@test(mark="fast")
async def test_leak_still_caught_by_slope_budget() -> None:
    """The same leak that no longer inflates peak still trips the slope budget."""
    with (
        assert_raises(AssertionFailure),
        assert_memory(slope_below=1024, rounds=12) as measurement,
    ):
        _leaked = [bytearray(128 * 1024) for _ in measurement.rounds]


@test(mark="fast")
async def test_flat_body_slope_stays_near_zero() -> None:
    """An empty round body must not manufacture growth from measurement machinery.

    The retained-samples list is preallocated and only plain ints are kept per
    round, so a flat body reports a near-zero slope rather than the machinery's
    own per-round allocation.
    """
    with assert_memory(slope_below=64, rounds=30) as measurement:
        for _ in measurement.rounds:
            pass
    assert_lt(measurement.growth_slope, 64)


@cases(mark="fast")
def test_invalid_round_counts_fail_before_user_work(rounds: int, warmup: int) -> None:
    """Accepted configurations cannot skip every requested measurement."""
    body_ran = False

    with (
        assert_raises(BadRequestError),
        assert_memory(peak_below=1, rounds=rounds, warmup=warmup),
    ):
        body_ran = True

    assert_false(body_ran)


test_invalid_round_counts_fail_before_user_work.case("zero-rounds", 0, 0)
test_invalid_round_counts_fail_before_user_work.case("negative-rounds", -1, 0)
test_invalid_round_counts_fail_before_user_work.case("negative-warmup", 1, -1)


@test(mark="fast")
def test_memory_round_limit_is_checked_before_user_work() -> None:
    """The Theil-Sen fit cannot accidentally allocate an unbounded pair list."""
    body_ran = False

    with (
        assert_raises(BadRequestError) as raised,
        assert_memory(peak_below=_MB, rounds=_MAX_MEMORY_ROUNDS + 1),
    ):
        body_ran = True

    assert_false(body_ran)
    assert_in("at most 1000", str(raised.exception))


@test(mark="fast")
def test_memory_round_limit_boundary_is_accepted() -> None:
    """The documented maximum is accepted before normal iterator enforcement."""
    body_ran = False

    with (
        assert_raises(RuntimeError),
        assert_memory(peak_below=_MB, rounds=_MAX_MEMORY_ROUNDS),
    ):
        body_ran = True
        raise RuntimeError

    assert_eq(body_ran, True)


@test(mark="fast")
async def test_sibling_tasks_cannot_overlap_memory_measurements() -> None:
    """Task-local context cannot permit two owners of process-global tracing."""
    first_entered = asyncio.Event()
    release_first = asyncio.Event()

    async def hold_measurement() -> None:
        with assert_raises(BadRequestError), assert_memory(peak_below=_MB):
            first_entered.set()
            await release_first.wait()

    first = asyncio.create_task(hold_measurement())
    await first_entered.wait()
    try:
        with assert_raises(BadRequestError) as raised, assert_memory(peak_below=_MB):
            pass
        assert_in("already active", str(raised.exception))
    finally:
        release_first.set()
        await first


@test(mark="medium")
def test_threads_cannot_overlap_memory_measurements() -> None:
    """The process-wide owner also coordinates independent thread contexts."""
    first_entered = Event()
    release_first = Event()
    thread_errors: list[BaseException] = []

    def hold_measurement() -> None:
        try:
            with assert_memory(peak_below=8 * _MB):
                first_entered.set()
                _ = release_first.wait(timeout=1)
        except BaseException as error:
            thread_errors.append(error)

    first = Thread(target=hold_measurement)
    first.start()
    assert_true(first_entered.wait(timeout=1))
    try:
        with assert_raises(BadRequestError) as raised, assert_memory(peak_below=_MB):
            pass
        assert_in("already active", str(raised.exception))
    finally:
        release_first.set()
        first.join(timeout=1)

    assert_false(first.is_alive())
    assert_eq(thread_errors, [])


@test(mark="fast")
async def test_memory_measurement_cannot_yield_to_sibling_tasks() -> None:
    """Suspending a process-global measurement would admit unrelated allocations."""
    with assert_raises(BadRequestError) as raised, assert_memory(peak_below=_MB):
        await asyncio.sleep(0)

    assert_in("must not await", str(raised.exception))


@test(mark="fast")
async def test_slope_budget_requires_ten_rounds() -> None:
    """A slope budget under ten rounds has no meaningful fit and is rejected."""
    with assert_raises(BadRequestError), assert_memory(slope_below=1024, rounds=3):
        pass


@test(mark="fast")
async def test_nesting_is_rejected() -> None:
    """A second measurement inside an active one corrupts the outer watermark."""
    with (
        assert_raises(BadRequestError),
        assert_memory(peak_below=_MB),
        assert_memory(peak_below=_MB),
    ):
        pass


@test(mark="fast")
async def test_unconsumed_rounds_iterator_is_rejected() -> None:
    """Asking for multiple rounds but never looping `m.rounds` is misuse."""
    with assert_raises(BadRequestError), assert_memory(peak_below=8 * _MB, rounds=12):
        pass


@test(mark="fast")
async def test_partial_rounds_iterator_is_rejected() -> None:
    """Breaking out of the rounds loop early leaves an incomplete fit."""
    with (
        assert_raises(BadRequestError),
        assert_memory(peak_below=8 * _MB, rounds=12) as measurement,
    ):
        for _ in measurement.rounds:
            break


@test(mark="fast")
async def test_peak_bytes_before_exit_is_rejected() -> None:
    """Reading the measurement before the block closes has no value yet."""
    with (
        assert_raises(BadRequestError),
        assert_memory(peak_below=8 * _MB) as measurement,
    ):
        _ = measurement.peak_bytes


@test(mark="fast")
async def test_custom_assert_reads_peak_bytes() -> None:
    """The measurement stays readable after exit for custom assertions."""
    with assert_memory(peak_below=8 * _MB) as measurement:
        payload = bytearray(_MB)
        del payload

    assert_ge(measurement.peak_bytes, _MB // 2)


@test(mark="fast")
async def test_child_created_during_measurement_can_measure_after_exit() -> None:
    """A copied task context does not extend the parent measurement's lifetime."""

    async def measure() -> int:
        with assert_memory(peak_below=8 * _MB) as child:
            _ = bytearray(_MB)
        return child.peak_bytes

    task: asyncio.Task[int] | None = None
    with assert_memory(peak_below=8 * _MB):
        task = asyncio.create_task(measure())
    assert_ge(await assert_is_not_none(task), _MB)

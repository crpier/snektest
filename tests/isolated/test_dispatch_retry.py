"""Bound recovery even if replacements die immediately after bootstrap."""

from snektest import assert_eq, test
from snektest.parallel import CaseManifest, _DispatchSchedule


@test(mark="fast")
def test_unsent_case_retries_once_then_releases_mutex_for_later_work() -> None:
    plan = tuple(
        CaseManifest(
            expected_failure_reason=None,
            file_path="test_dispatch.py",
            func_name=f"test_{index}",
            markers=(),
            mutex="serial",
            ordinal=index,
            params_part="",
        )
        for index in range(2)
    )
    schedule = _DispatchSchedule(plan, workers=1, fail_fast=False)
    assert_eq(schedule.reserve(0), 0)
    assert_eq(schedule.retry_unsent(0), True)
    assert_eq(schedule.reserve(1), 0)
    assert_eq(schedule.retry_unsent(1), False)
    schedule.complete_crash(1, exit_code=17)
    assert_eq([result.ordinal for result in schedule.drain()], [0])
    assert_eq(schedule.reserve(2), 1)
    assert_eq(schedule.retry_unsent(2), True)

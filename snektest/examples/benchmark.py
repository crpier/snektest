"""Sync and async benchmark examples.

Each measurement context is single-use. Create a fresh context for each region,
and access or advance its rounds iterator only inside that active context.
In baseline comparison mode, `baseline limit=<…>` shows the effective median
threshold, after accounting for the regression allowance and noise floor.
For updates, select each case only once and name each region distinctly.
"""

lazy import asyncio

lazy from snektest import assert_benchmark, test


@test(mark="fast")
def test_list_copy_latency() -> None:
    """Assert a synchronous operation's median latency."""
    with assert_benchmark(
        name="list copy",
        median_below=0.01,
        median_regression_below=0.10,
        regression_noise_floor=0.000001,
        rounds=20,
        warmup=3,
    ) as timing:
        for _ in timing.rounds:
            _ = list(range(100))


@test(mark="fast")
async def test_async_checkpoint_latency() -> None:
    """Assert async latency directly on snektest's event loop."""
    with assert_benchmark(
        name="async checkpoint",
        median_below=0.01,
        median_regression_below=0.10,
        regression_noise_floor=0.000001,
        rounds=20,
        warmup=3,
    ) as timing:
        for _ in timing.rounds:
            await asyncio.sleep(0)

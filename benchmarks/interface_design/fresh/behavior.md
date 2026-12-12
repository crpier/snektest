Use from probe import assert_blocked for waiting operations. It starts the coroutine, waits for an asyncio.Event, verifies pending on entry and drains on exit. await job.cancel() verifies cancellation. For a retry, clear the event before the trigger then await job.still_blocked(until=event). Events are sticky; keep them separate per operation. Waits default to one second; use ordinary asyncio for other work.

Example for an unrelated paused printer:

    checked = asyncio.Event()
    async with assert_blocked(printer.print_page(checked=checked.set), until=checked) as job:
        printer.resume()
        assert_eq(await job.completes(), "printed")

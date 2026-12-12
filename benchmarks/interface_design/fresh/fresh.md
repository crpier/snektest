Use from probe import assert_blocked for waiting operations. It calls a coroutine factory with a fresh synchronous callback, waits for that operation's check, verifies pending on entry and drains on exit. await job.cancel() verifies cancellation. For a retry, wrap the trigger in async with job.still_blocked(): ... to require a NEW check and verify pending on exit. Waits default to one second; use ordinary asyncio for other work.

Example for an unrelated paused printer:

    async with assert_blocked(lambda check: printer.print_page(checked=check)) as job:
        printer.resume()
        assert_eq(await job.completes(), "printed")

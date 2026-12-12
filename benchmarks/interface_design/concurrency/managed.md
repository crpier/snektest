Use the provided typed task helper for contenders: from probe import test_task. async with test_task(coro, timeout=1.0) as job starts the coroutine. await job.wait_for(event) waits for an asyncio.Event object, job.assert_pending() checks it hasn't completed, await job.cancel() cancels and verifies cancellation, await job.result() returns the value. Exit drains the task. These waits have a default one-second bound.

Printing example: check both exclusion and progress. After cancellation try again while still paused. printer.checked signals every attempt.

    printer.checked.clear()
    async with test_task(printer.print_page()) as abandoned:
        await abandoned.wait_for(printer.checked)
        abandoned.assert_pending()
        await abandoned.cancel()
    printer.checked.clear()
    async with test_task(printer.print_page()) as job:
        await job.wait_for(printer.checked)
        job.assert_pending()
        printer.resume()
        assert_eq(await job.result(), "printed")

Use the provided typed assertion for contenders: from probe import assert_blocked. async with assert_blocked(coro, until=event, timeout=1.0) as job starts the coroutine, waits for an asyncio.Event object, then verifies it hasn't completed before entering the body. await job.cancel() cancels and verifies cancellation, await job.completes() returns the value. For a subsequent fresh checkpoint use await job.still_blocked(until=event). Exit drains the task. These waits have a default one-second bound. Use ordinary asyncio for other operations.

Printing example: check both exclusion and progress. After cancellation try again while still paused. printer.checked signals every attempt.

    printer.checked.clear()
    async with assert_blocked(printer.print_page(), until=printer.checked) as abandoned:
        await abandoned.cancel()
    printer.checked.clear()
    async with assert_blocked(printer.print_page(), until=printer.checked) as job:
        printer.resume()
        assert_eq(await job.completes(), "printed")

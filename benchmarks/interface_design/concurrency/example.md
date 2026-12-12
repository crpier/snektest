Worked example for a different application: printing is paused and printer.checked signals every attempt, including successful ones. Check both exclusion and progress: a job must still be waiting at a fresh signal while paused, then finish with the right result when resumed. Check cancellation separately and try again while the original constraint still holds.

    async with asyncio.timeout(1), asyncio.TaskGroup() as group:
        printer.checked.clear()
        abandoned = group.create_task(printer.print_page())
        await printer.checked.wait()
        assert_false(abandoned.done())
        abandoned.cancel()
        with assert_raises(asyncio.CancelledError):
            await abandoned
        printer.checked.clear()
        job = group.create_task(printer.print_page())
        await printer.checked.wait()
        assert_false(job.done())
        printer.resume()
        assert_eq(await job, "printed")

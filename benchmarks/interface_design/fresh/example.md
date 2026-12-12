Use asyncio for concurrent work. An asyncio.Event is sticky; clear it before triggering a new check and use separate events for distinct operations. A pending observation is meaningful only at a known checkpoint.

Example for an unrelated paused printer:

    async with asyncio.timeout(1), asyncio.TaskGroup() as group:
        checked = asyncio.Event()
        job = group.create_task(printer.print_page(checked=checked.set))
        await checked.wait()
        assert_false(job.done())
        printer.resume()
        assert_eq(await job, "printed")

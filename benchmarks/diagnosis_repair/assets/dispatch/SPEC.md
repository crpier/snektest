# Destination dispatcher

Use `Dispatcher` on one asyncio event loop to run outbound jobs at
`await dispatcher.run(key, work)`. The dispatcher calls the zero-argument
async work only when admitted, and returns its result or propagates its
exception. Jobs for the same key run one at a time in submission order;
different keys can run independently. A cancelled call must not prevent
eligible jobs from running. A call cancelled before its work starts does
not call the work; cancellation of running work reaches that work.

`max_waiting_per_key` is a nonnegative backlog limit, excluding the occupied
slot. `run` raises `QueueFull` before invoking work if the backlog is full.
`try_run` does not queue: it raises `QueueFull` with limit zero if that key
is occupied. `QueueFull` exposes the key and applicable limit. `load(key)`
reports whether the slot is occupied and how many jobs are queued. Do not
await work for the same key from inside an admitted job for that key.

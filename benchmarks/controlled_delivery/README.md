# Controlled publication reproduction

This is the small, runnable slice of the document-service research. The frozen
service modules, consumer property, and two independent fault patches are
copied from the experiment. No watcher, recovery job, HTTP server process, or
Celery worker is needed. The `.py.txt` files are inert in this checkout; the
launcher materializes disposable copies. This is not part of the regular test
suite or a benchmark of framework speed.

## Run locally

Use Bash, `patch`, GNU `timeout` (`gtimeout` on macOS), a local GIL-enabled
CPython 3.15, and trusted local `redis-server` and `redis-cli` executables
(Redis 7.4.12 in the lab). The commands below use the Snektest checkout and pin
the direct Python dependencies to the lab versions. They use `uv` offline:
prepare a private `UV_CACHE_DIR` with the needed wheels and build dependencies
first, or use the existing-environment alternative below. Missing dependencies
are an error, not a reason to fall back to another service or environment.

From the Snektest repository root:

```bash
repo=$(pwd -P)
redis_server=/absolute/path/to/redis-server
redis_cli=/absolute/path/to/redis-cli
export UV_CACHE_DIR=/absolute/path/to/prepared-private-uv-cache
export XDG_CACHE_HOME=/absolute/path/to/private-xdg-cache

reproduce() {
    uv run --offline --no-config --no-project --isolated --no-python-downloads \
        --python 3.15 --with "$repo" \
        --with 'flask==3.1.3' --with 'celery==5.6.3' --with 'kombu[redis]==5.7.0' \
        --with 'redis==8.2.0' --with 'hypothesis==6.170.27' \
        -- bash "$repo/benchmarks/controlled_delivery/run.sh" "$redis_server" "$redis_cli" "$@"
}

reproduce frozen --collect-only
reproduce frozen
reproduce cleanup-pending   # expected exit 1
reproduce early-publish     # expected exit 1
```

If you already have those packages and Snektest in a dedicated local virtual
environment, put its `bin` first on `PATH` and use the same launcher:

```bash
PATH="/absolute/path/to/venv/bin:$PATH" \
    bash "$repo/benchmarks/controlled_delivery/run.sh" "$redis_server" "$redis_cli" frozen
```

**Use the launcher, not the printed `Rerun:` command or the materialized test
on its own.** The test purges its queues and deletes its app data between
examples. The launcher creates a fresh private workspace under `/tmp`, disables
Redis TCP and persistence, uses a socket inside that workspace, and runs Redis,
its readiness probe, and Snektest with clean environments. It never accepts a
state directory or broker address from the caller. It bounds Redis and the test
command, reaps its own Redis supervisor, and removes only its private workspace
on exit. A forced kill can bypass shell cleanup.

## Expected observations

Collect-only lists `test_publication.py::test_publication_order`. Every example
uploads revision 1, consumes the real Redis queue heads to build and render it,
and then varies the order of cleanup, replacement, and delivery of the pending
revision-1 publication. After each action it observes the Flask status and
preview endpoints; it then checks revision 2 can complete. The test runs the
addressed Celery tasks synchronously via `apply(throw=True)`. It controls the
order of pending deliveries, not concurrency inside a job or the worker loop.

| Variant | Exit | Observation |
| --- | ---: | --- |
| `frozen` | 0 | All checked orders pass, including revision-2 recovery. |
| `cleanup-pending` | 1 | `cleanup → publish → replace`: before replacement, revision 1 stays `pending` when it should be `ready`. |
| `early-publish` | 1 | `cleanup → replace → publish`: stale publication makes revision 2 `ready` when it should still be `pending`. |

Both fault runs should be assertion failures, not infrastructure errors or
timeouts. The reported permutation is an input: a later action may not have
executed when the assertion fails. Replay through the launcher with the same
variant; it creates a fresh broker and app state each time.

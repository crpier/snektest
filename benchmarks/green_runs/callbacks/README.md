# Asyncio callback attribution probe

**Recommendation:** Do not turn these loop notifications into test or fixture
errors by default. Public APIs expose a handle's effective context, not whether
its callback actually let the exception escape, who scheduled it, or whether the
application already handled it. Document the boundary and check the awaited
application outcome. An explicitly opted-in observer could report *callback-shaped
notifications from a live context* as advisory evidence, not certify failures.

Tested against the installed Snektest 0.17.0 wheel on Linux, GIL-enabled
CPython 3.15.0's standard asyncio loop, with debug off and on. The embedded run
exercised real test and function-fixture lifetimes, with separate lab ContextVar
markers; it does not read Snektest's internal owner or modify test outcomes.

- A native `call_soon` exception reached the scoped handler in the live test's
  context. Fixture setup and teardown each reached it in the distinct fixture
  context. An unrelated host callback during the live test had no marker.
  Copied test/fixture contexts still identified their **retired** owners in the
  next test: a marker alone is insufficient. A host-scheduled handle using a
  copied test context looked owned; a test-scheduled handle with `Context()`
  looked unrelated. Effective context is not scheduling provenance.
- `call_exception_handler` re-delivered one actual payload with identical dict,
  Handle, exception and traceback objects; the callback only raised once. A
  fresh handled exception reported manually with the same keys/message and a
  real owned Handle also had a traceback and satisfied
  `sys.exception() is exception`. Neither deduplication nor that exception-state
  check fixes false positives. A message-only application notice was forwarded
  without classification. Traceback frame shape is not a public origin protocol.
- Direct chaining let the previous application handler see the same payload,
  active context and traceback locals. The destructive control showed that
  clearing frames first removes the application's view of callback locals even
  though the traceback object is unchanged. Normal exit restored the prior
  handler; exceptional exit restored `None`. A replacement during the embedded
  run bypassed the observer and stayed installed after exit. Don't overwrite a
  replacement, mutate/clear tracebacks, or retain them for reporting.

The first embedded run returned two passes, no background diagnostics and no
fixture teardown failures. The separate handler replacement scenario passed too.
`evidence.txt` is path-free output; no assertions depend on asyncio's logs.

## Replay

Run in the archive directory with `wheel` set to the absolute path of the
installed-release input `snektest-0.17.0-py3-none-any.whl` (SHA-256
`8482e774f68cea44fb7aad9378ef551220c40081e7d3b4d512983672a5881ab6`). Use CPython
3.15 and uv. The `.py.txt` files are inert under discovery.

```bash
lab=$(mktemp -d)
export UV_CACHE_DIR="$lab/.uv-cache" XDG_CACHE_HOME="$lab/.cache"
export UV_PYTHON_DOWNLOADS=never
uv venv --python 3.15 "$lab/.venv"
python="$lab/.venv/bin/python"
uv pip install --offline --no-deps --python "$python" "$wheel"
cp callback_lab.py.txt "$lab/callback_lab.py"
cp test_callback_probe.py.txt "$lab/test_callback_probe.py"
cd "$lab"
"$python" -E -s -B -m snektest --no-cache --collect-only test_callback_probe.py
for debug in False True; do
  timeout 15 "$python" -E -s -B -c \
    "import asyncio; from callback_lab import main; asyncio.run(main(), debug=$debug)" || exit
done
```

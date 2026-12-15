# When a test suite changes or fails

These studies use the [settlement benchmark](../settlement/README.md) and smaller
isolated consumers. They ask different questions. A deliberately broken program
that fails the expected assertion is useful evidence; an error starting a service
or a timeout is not equivalent. A study launcher exiting successfully means its
observations matched, not that every test body passed.

- **[What survived six product releases?](GRADING.md)** Only a change to the
  CSV contract required editing existing expectations. The replacement renderer
  needed no test changes. All nine historical defects and five new controls
  still produced direct assertion failures in the final suite.
- **[What failed inside the worker?](diagnostics/CONTRASTS.md)** The exporter
  had raised `IsADirectoryError` instead of scheduling a retry. Observing the
  first task outcome made that visible. Lazy messages and Python exception notes
  carried the same useful facts as a context manager. [Replay](diagnostics/README.md)
  includes a separate offline quickfix reader, not the editor integration.
- **[Who owns the transaction?](fixtures/README.md)** In a 39-fixture graph,
  a commit-on-normal-exit context manager inside a fixture committed after a
  body error. Moving the transaction around the operation let it see the error
  and roll back. The replay also checks partial setup, cached failures, teardown
  order and `ContextVar` restoration.
- **[Why did the failed test pass on rerun?](editor/README.md)** Follow a
  report discrepancy and a shared-cache bug from the first failure to verified
  repairs. The standalone [Neovim prototype](../editor_loop/README.md) now
  distinguishes a passing saved selection from replaying the original order
  and shows nested messages and notes. No editor setup is installed.
- **[Which CLI work is redundant?](#cli-phase-check)** Opening progress
  needs parsed flags, not a preliminary copy of the project defaults.

Use the per-study instructions and fresh private scratch directories. The
service studies need Linux, an installed matching wheel and the settlement
prerequisites. The SQLite fixture graph needs no broker. Keep raw logs private;
short diagnostic notes do not redact exception text, source or captured output.
These are single-host experiments, not estimates of human debugging speed,
production reliability, or framework-wide detection rates.

## CLI phase check

In a configured project, the standalone and embedded CLI paths each parsed once
but called `configure()` twice, with or without a progress file. Reading progress
options directly from parsed flags reduced that to one call without changing
what the command ran. This is a dependency simplification, not a speed claim.
Loading configuration first instead lost sidecar evidence for malformed settings
and changed which error won when the progress path already existed.

Run the [probe](probe_cli.py.txt) from a Linux checkout with the locked dev
environment. It checks the README's two selections via the module launcher,
aliases, `./examples`, a named row locally and with one worker, inverse flags,
and a configured JUnit/progress collision. The phase counts are observations
from `cProfile`, not a public interface. Compare against `9ed4d86` for the
original counts.

```sh
scratch=$(mktemp -d)
export UV_CACHE_DIR="$(uv cache dir)"
XDG_CACHE_HOME="$scratch/cache" uv run --locked python -B \
  benchmarks/testing_evolution/probe_cli.py.txt --source "$PWD" --scratch "$scratch"
uv run --locked snektest --no-cache tests/meta/test_cli_output_mode.py tests/meta/test_progress.py
```

Keep the inverse flags: disabling a project default is different from omitting
an option. Likewise, an exact rerun, saved failures and an order replay select
different inputs. A shorter help path need not change those behaviors.

# Running Tests

Run `snektest` from your project directory. To try the first two selectors,
use the file from the [quick start](https://github.com/crpier/snektest/blob/main/README.md#quick-start). Substitute your own paths,
markers and search terms for the other examples.

| Task | Command |
| --- | --- |
| Run a file | `snektest test_shipping.py` |
| Run one test | `snektest test_shipping.py::test_shipping_is_free_at_threshold` |
| Preview selectors without running test bodies | `snektest --collect-only` |
| Filter by [marker](markers.md#marking-tests) | `snektest --mark fast` |
| Search [names, cases, paths and markers](#keyword-selection) | `snektest -k "fixture and not teardown"` |
| Preview a selection in one directory | `snektest tests/ -k "graphql or openapi" --collect-only` |
| Allow an intentionally empty marker selection | `snektest --allow-empty --mark fast` |
| [Rerun the last failures](#rerun-the-last-cli-failures) | `snektest --failed` |
| Show passing tests as they finish | `snektest --verbose` |
| Stop at the first failure, error, XPASS or function teardown failure | `snektest --fail-fast` |
| Debug the first failure locally | `snektest --pdb` |
| Show the ten slowest tests and their selectors | `snektest --durations 10` |
| Use four [worker processes](workers.md#execution-model) or choose a count automatically | `snektest --workers 4` or `snektest -n auto` |
| Set the [async body timeout](workers.md#execution-controls) to five seconds | `snektest --timeout 5` |
| Disable the async body deadline, not cleanup limits | `snektest --no-timeout` |
| Show stdout and stderr without capture | `snektest -s` |
| Write one [JSON document](reports.md#collection-and-reports) to stdout | `snektest --json-output` |
| Keep uncaptured output inside that document | `snektest -s --json-output` |
| List supported JSON schema versions | `snektest --output-schema-versions` |
| Run under coverage.py, if installed | `coverage run -m snektest` |

For a JUnit report, create the destination directory first. The console
report still appears.

```sh
mkdir -p reports
snektest --junit-output reports/snektest.xml
```

Use `snektest --examples` to list bundled examples and `snektest ./examples`
to run tests in a directory of that name. Bare `examples` and `example NAME`
are informational commands, even when those directories exist.

## CLI startup and warnings

Standalone CLI commands enable **context-aware warnings** before collection,
including in workers. Explicit Python settings win: use
`python -X context_aware_warnings=0 -m snektest ...` or set
`PYTHON_CONTEXT_AWARE_WARNINGS=0` to opt out. `-X` takes precedence over the
environment; `-E`/`-I` ignore the environment, not the CLI default. Already-enabled
interpreters and explicit opt-outs do not restart.

Otherwise the CLI relaunches the same interpreter, preserving its venv, options,
arguments and streams. POSIX keeps the PID and inherited ignored signals; Windows
uses a waiting parent and propagates the child exit status. Interpreter/site
startup hooks may repeat; collection starts only after the policy is established.
Library imports, programmatic runners, and direct `snektest.cli.main` calls leave
the embedding application's startup policy untouched. See
[CLI startup policy](https://github.com/crpier/snektest/blob/main/docs/cli-startup.md) for process, signal, and startup-hook
limits.

## POSIX signals and background jobs

The CLI preserves inherited ignored SIGINT, SIGQUIT and SIGHUP; it does not
normalize background-job signals. Noninteractive shell `&` jobs commonly ignore
SIGINT/SIGQUIT; `nohup` concerns SIGHUP, not a SIGINT reset. Normal SIGINT requests
interruption (exit 2, an `interrupted` JSON error when shutdown completes).
Caught custom handlers cannot survive exec or worker spawn; an in-process custom
handler is preserved when no bootstrap relaunch is needed. Application signal
tests should explicitly establish their child's signal state before exec instead
of changing runner-global handlers. This applies locally and with workers.

A SIGINT sent only to the worker coordinator may terminate children without
fixture teardown. Local cooperative cleanup is bounded for async work, not hard
interruption of arbitrary sync code. SIGKILL/hard interruption may prevent cleanup
and final JSON; Snektest does not contain arbitrary subprocess trees.
See [CLI startup policy](https://github.com/crpier/snektest/blob/main/docs/cli-startup.md#posix-signal-policy-108) for the tested
SIGINT-only background reset recipe and foreground/background/custom-handler
semantics. There is no signal-normalization flag; use an explicit launcher when
interruptible background execution is desired.

## Project defaults

Set only the defaults your team wants to change, in the nearest `pyproject.toml`:

```toml
[tool.snektest]
test_paths = ["tests"]
```

Paths in this table are relative to the project file. Override a setting for
one command without editing the project:

| Setting | Accepted value | One-command override |
| --- | --- | --- |
| `test_paths` | List of test paths or selectors | Positional filters |
| `mark` | `"fast"`, `"medium"`, or `"slow"` | `--mark MARK` or `--no-mark` |
| `backend` | `"asyncio"` or `"trio"` (requires the extra) | `--backend NAME` |
| `timeout` | Positive finite seconds or `false` | `--timeout SECONDS` or `--no-timeout` |
| `capture_output` | Boolean | `--capture-output` or `-s` |
| `json_output` | Boolean | `--json-output` or `--no-json-output` |
| `junit_output` | Report path | `--junit-output PATH` or `--no-junit-output` |

For example, `snektest --no-mark --no-json-output` uses your configured test
paths but includes unmarked tests and prints to the console. `--failed` is a
separate selection: it uses the cache instead of configured paths and marks.
The last JSON/console flag wins even on usage errors; without one, a valid
configured JSON default also applies if the progress file cannot be opened.
Informational commands bypass project configuration. Invalid UTF-8, unknown
keys and invalid values are configuration errors (exit 2).

## Keyword selection

`-k EXPR` / `--keyword EXPR` applies pytest-style, case-insensitive substring
matching to function names, parameter-case IDs, marker names, and file/directory
names relative to the nearest project `pyproject.toml`, or the working directory
if none exists. The root is fixed before imports. Each component of the resolved
path is searched separately. The checkout's name and absolute parent directories
are excluded; files outside the project expose only their basename.
Function names include their bracketed parameter-case ID.

Use lowercase `not`, `and`, `or`, in that precedence order, and parentheses.
Quote the whole expression in your shell. Bare terms support Unicode word
characters and `: + - . [ ] / \`. Inside the expression, single or double quotes
make a nonempty phrase one literal term, including spaces, punctuation, and
operator words. Backslash escapes the matching quote or another backslash;
other backslashes remain literal. For example, `snektest -k '"Alice reconnects first" and slow'`
selects that phrase on slow tests. This is substring matching, not regex, glob,
or marker argument matching. Unlike pytest, arbitrary
function attributes and extra keyword metadata are not searched. An empty expression
matches everything. Repeating `-k` or `--keyword` is a usage error.

`-k slow` matches both a `slow` marker and a name like `test_slow_connection`;
`--mark slow` matches only the marker. Keyword selection intersects with `--mark`
and positional selectors. Positional selectors are validated first, then keyword
and marker filtering apply to their combined cases. A positional file may have
no marker or keyword matches if another contributes matches. Empty positional
files and missing explicit functions/cases still fail under the usual rules.
An empty final selection fails unless `--allow-empty` is set. If both keyword
and marker filters are active, the empty-selection error names both.

Keyword selection preserves order and repeated selectors, works with workers
and `--collect-only`, and validates syntax before imports. It does not avoid
collection imports or schema generation; narrow positional paths to reduce that
cost. There is no `pyproject.toml` keyword default. Programmatic runners accept
`keyword=`. Use exact selectors for reruns and `-k` for discovery.

## Troubleshoot order-sensitive failures

Use `--reverse` to reverse the selected test occurrences, or `--shuffle SEED`
with an ASCII decimal seed from `0` to `4294967295` inclusive. Both change only
the plan after collection and filtering, preserving repeated occurrences. Choose
one flag once, for local execution or `--collect-only`. Neither flag can be used
with `--workers` (even `1` or `auto`), `--failed`, or informational commands.
The shuffle algorithm is private and does not seed Python's global random
number generator; a seed can produce the original order or the same order as
another seed.

Compare the normal run with one reordered run of the same selection. For example,
after saving the bundled `parametrize` example:

```sh
snektest --no-cache test_parametrize.py
snektest --no-cache --reverse test_parametrize.py
snektest --collect-only --reverse test_parametrize.py
```

Substitute `--shuffle 42` for `--reverse` in both commands to try a seeded
shuffle. Preview with the same selectors (in the same argument order) and filters
to see the current plan without running bodies. `--no-cache` preserves failure
history. Each run follows normal fixture lifetimes and stop rules: reordering
does not add executions or reset shared state between tests. A change in the
outcome is a clue to investigate, not proof of an order dependency.

On an actionable failure in a reordered console run (including session or run
fixture teardown), `Replay order:` gives a command for the whole selection, not
just the cases that ran or failed. Use the same launcher, Python and Snektest
versions, working directory, environment, and unchanged project and ordered
inputs. The generated command uses `--no-cache` and omits report, progress,
and baseline writes. If it only gives advice, rerun the original invocation
with `--no-cache`. Use `Rerun:` to run a single exact failing case, or `--failed`
to select the last cached actionable occurrences; neither replays the whole plan.

## Rerun the last CLI failures

```sh
snektest --failed --collect-only       # Preview without changing history
snektest --failed                     # Run only the saved occurrences
snektest --failed --mark fast -k price # Narrow the saved selection
snektest --no-cache                    # Run without reading or updating history
```

`--failed` selects failures, errors, XPASS, and function fixture teardown failures
from the last completed CLI run. It keeps result order and repeated occurrences,
with one selector per actionable occurrence. It does not attribute session or run
fixture teardown failures to tests or include tests not reached by fail-fast.
Snektest never retries automatically.

Each completed execution replaces the snapshot, including a `--failed` rerun or
a filtered run. A passing subset replaces earlier failures with an empty list.
Collect-only (including `--failed --collect-only`), info actions, usage and
collection errors, infrastructure failures, interruptions, report or baseline
write errors, and programmatic calls leave history unchanged. Cache writes are
best effort and don't affect the result.

`--failed` ignores configured `test_paths` and `mark`; other settings come from
the current invocation, not the saved run. Explicit `-k` and `--mark` intersect
with the saved cases after all exact selectors are validated. A stale selector
(e.g. a renamed file, test, or case ID) exits 2 before any body runs, even with
`--allow-empty`. Missing or invalid history also exits 2. Run a normal test
selection with caching enabled to replace unusable history; there is no fallback
to discovery.
A saved empty list is an intentional zero-test success, including in collect-only
and JSON modes. If explicit narrowing filters out all cases from a nonempty
list, the usual `--allow-empty` rule applies.

Use `--failed` once and without positional selectors, info actions,
`--reverse`, `--shuffle`, `--update-benchmark-baseline`, or `--no-cache`. The private per-user cache is
`snektest/last-failed/<digest>.json` under an absolute `$XDG_CACHE_HOME` if set
(on any OS), otherwise `%LOCALAPPDATA%` on Windows, `~/Library/Caches` on macOS,
or `~/.cache`. The digest is the SHA-256 of the resolved directory containing the
nearest `pyproject.toml`, or of the resolved working directory if there is none.
The bounded version-1 file stores only exact selectors, not output or settings.
On POSIX a working directory containing `::` supports relative selectors.
Replay from a directory where the relative test path itself still excludes `::`.
Paths, test names, and case IDs can themselves be sensitive; keep secrets out of
them or use `--no-cache` to opt out.

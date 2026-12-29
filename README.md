# snektest

Snektest is a Python testing framework for typed, synchronous and asynchronous
tests. Write ordinary functions, use Python `assert`, and call fixtures directly.

[Quick start](#quick-start) · [Documentation](https://crpier.github.io/snektest/) ·
[Running tests](docs/guides/running.md#running-tests) · [Assertions](docs/guides/assertions.md#assertions-reference) ·
[Integration cookbook](docs/integration/README.md)

## Installation

Snektest requires Python 3.15 or newer. Use [GIL-enabled CPython 3.15](#compatibility)
for a supported runtime. In a uv project, install it as a development dependency:

```bash
uv add --dev snektest
```

## Quick Start

Save this self-contained example as `test_shipping.py`:

```python
from snektest import test


def shipping_cost(subtotal: int) -> int:
    return 0 if subtotal >= 50 else 5


@test
def test_shipping_is_free_at_threshold() -> None:
    assert shipping_cost(50) == 0
```

From the project directory, run all tests, then run just that test:

```bash
uv run snektest
uv run snektest test_shipping.py::test_shipping_is_free_at_threshold
```

Snektest discovers `test_*.py` files and runs functions decorated with `@test`.
In your own tests, import the implementation you want to check.

The rest of this guide uses `snektest` for brevity. In a uv project, prefix it
with `uv run` as above.

## Optional dependencies

The base install includes asyncio support and Hypothesis. Add extras for the
features you use, for example `uv add --dev 'snektest[schema,typing]'`.

| Extra | Use it for |
| --- | --- |
| `typing` | [Static contracts](docs/guides/typing.md#python-native-type-contracts) checked with the pinned ty version |
| `schema` | [OpenAPI](docs/guides/openapi.md#openapi-contract-testing) and [GraphQL](docs/guides/graphql.md#graphql-contracts) contract tests |
| `anyio` | [AnyIO APIs](docs/guides/async.md#anyio-and-native-async-backends) in tests and fixtures |
| `trio` | The [Trio backend](docs/guides/async.md#anyio-and-native-async-backends) selected with `--backend trio` |

## Type checking is part of the contract

Snektest does not type-check ordinary tests before running them. Run ty
separately in your editor or CI. For a new project, use the `typing` extra
so ordinary checks and [typing contracts](docs/guides/typing.md#python-native-type-contracts)
use the same checker version:

```sh
uv add --dev 'snektest[typing]'
uv run ty check --error all
```

If your project already depends on ty, check that its version constraint
allows the version pinned by `snektest[typing]` before adding the extra.
You can use your existing checker for ordinary tests without the extra.

The checker validates case registration against the full test signature and
tracks the values returned by fixture calls.
Collection also checks call shape, case IDs, and that each case table is
nonempty. It does not check types against annotations at runtime.
`ty check --error all` reports a bare forgotten async helper or fixture call
as `unused-coroutine`; decorated async fixture calls are typed as
`types.CoroutineType`. Don't rely on a runtime warning to fail the test.

## Where to go next

- [Write an async test with a fixture](docs/guides/index.md#beyond-the-first-test) or
  [register named cases](docs/guides/cases.md#parameterized-tests).
- [Choose assertions](docs/guides/assert.md#rich-assertions), [capture logs](docs/guides/logging.md#explicit-log-capture)
  or [test properties with Hypothesis](docs/guides/properties.md#property-based-testing-with-hypothesis).
- [Select tests](docs/guides/running.md#keyword-selection), [rerun failures](docs/guides/running.md#rerun-the-last-cli-failures),
  [use workers](docs/guides/workers.md#execution-model) or [produce JSON and JUnit reports](docs/guides/reports.md#collection-and-reports).
- [Embed the runner](docs/guides/embedding.md#embedding-snektest) or [set up the agent skill](docs/guides/agents.md#optional-library-skill).

For offline help, run `uv run snektest --agent-docs` for the topic index
or `uv run snektest --examples` for runnable examples.

## Compatibility

The release gate defines supported environments. `requires-python = ">=3.15"`
allows installation on newer Python versions, but the tested support guarantee
is narrower:

| Runtime | Linux | macOS | Windows |
| --- | --- | --- | --- |
| CPython 3.15 (GIL-enabled) | Supported | Supported | Supported |
| CPython 3.15 (free-threaded) | Not supported | Not supported | Not supported |
| CPython 3.16+ | Not yet verified | Not yet verified | Not yet verified |
| Other Python implementations | Not supported | Not supported | Not supported |

The GitHub Actions release matrix is configured to use the same release-health
command on Ubuntu, macOS, and Windows. Free-threaded CPython remains unsupported
until the complete suite and dependency graph pass on that build.

Inspect the installed version with `uv run snektest --version` or
`snektest.__version__`.

### Lazy imports

Snektest uses explicit lazy imports. Importing the package, declaring a plain
test or requesting `--help` does not initialize Hypothesis or schema engines.
Collection still resolves top-level imports in test modules and their package
siblings before running tests, so import errors, output and warnings appear
during collection. Function-local imports
run when the function executes. See [import policy and verification](docs/lazy-imports.md)
for library initialization, forced-lazy execution and third-party limitations.

## Project information

Snektest is distributed under the [MIT License](LICENSE). See
[CHANGELOG.md](CHANGELOG.md) for release notes. Report vulnerabilities privately
using the instructions in [SECURITY.md](SECURITY.md).

For engineering notes and local documentation builds, see the [documentation index](docs/README.md).

### Release health

Contributing to Snektest? From the repository root, install the locked
development dependencies and run the complete gate before opening a pull request:

```sh
uv sync --locked --group dev
uv run --locked python scripts/release_check.py
```

When enabled, GitHub Actions runs the same gate on Python 3.15 under Linux,
macOS and Windows with a 15-minute job timeout. The gate checks the lock,
formatting, lint, ty, production dependency advisories, all tests in normal
and forced-lazy modes, 90% core-package coverage, artifact manifests and
independent wheel and source-archive installations.

For versioning, local rehearsals and publication, follow the
[release runbook](docs/releasing.md).

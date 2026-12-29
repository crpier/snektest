# Documentation index

## Using Snektest

Start with the [installation and first test](../README.md#quick-start).
The [guide index](guides/index.md) covers writing, running and integrating tests.
For design choices, see [testing philosophy](testing-philosophy.md) and
[resource ownership](resource-ownership.md). Try the [integration cookbook](integration/README.md)
or [controlled stateful testing](controlled-stateful-testing.md) for worked examples.

## Building the searchable guides

Run from the repository root. The static site uses only `docs/guides/` and
the navigation in [mkdocs.yml](../mkdocs.yml). The isolated docs tool uses
Python 3.13, not the Python 3.15 interpreter used to run Snektest.

```sh
uvx --python 3.13 --from mkdocs==1.6.1 --with mkdocs-material==9.7.6 mkdocs build
uvx --python 3.13 --from mkdocs==1.6.1 --with mkdocs-material==9.7.6 mkdocs serve
```

The build checks links and navigation in strict mode and replaces the ignored
`site/` directory. Open http://127.0.0.1:8000/ during preview. Search needs
HTTP; opening a local HTML file is not equivalent. Neither command publishes.

Add guide pages directly under `docs/guides/` and list them in the navigation.
Link to other guide files with relative Markdown paths. Use absolute GitHub
links for repository material outside the site.

The typing and GraphQL pages are copies of installed topics with the heading
promoted one level. Edit [the installed source](../snektest/agent_docs.py),
then refresh both pages and check the examples and topic parity:

```sh
uv run --locked python - <<'PY'
from pathlib import Path
from snektest.agent_docs import get_agent_docs

for topic in ("typing", "graphql"):
    page = get_agent_docs(topic).removeprefix("#").rstrip() + "\n"
    Path(f"docs/guides/{topic}.md").write_text(page, encoding="utf-8")
PY
uv run --locked snektest tests/meta/test_doc_blocks.py tests/meta/test_agent_docs.py
```

## Engineering reference

- [CLI startup](cli-startup.md), [collection errors](collection-errors.md),
  [progress events](progress.md) and [lazy imports](lazy-imports.md)
- [Backend behavior](async-backends.md), [timeout decision](adr/0001-hard-timeout-boundary.md),
  [temporary directories](temporary-directories.md) and [log capture](log-capture.md)
- [Native assertions](native-assertions.md), [equality diagnostics](equality-diagnostics.md)
  and [type contracts](type-contracts.md)
- [Release runbook](releasing.md) and [backlog](backlog.md)

## Research and historical reviews

These reports describe the revisions studied, not the current API contract.

- [Architecture review](architecture-review.md), [interface audit](interface-audit.md)
  and [public surface review](public-surface.md)
- [Large-suite memory measurements](large-suite-memory.md) and
  [authoring benchmarks](../benchmarks/README.md)

## Publishing the guides

[GitHub Pages](https://crpier.github.io/snektest/) serves the root of the
`gh-pages` branch. Only generated files go there. Merging into `main` does
not refresh the site. No Actions workflow or package release is required.

With approval to publish, use a clean, isolated checkout of the verified
`origin/main` revision. Fetch the current Pages branch before deploying so
its history is preserved. If the push is rejected, reconcile rather than
forcing it.

```sh
git fetch origin main gh-pages
git status --short
git rev-parse HEAD origin/main
# Continue only if status is clean and both revisions match.
uvx --python 3.13 --from mkdocs==1.6.1 --with mkdocs-material==9.7.6 mkdocs gh-deploy --remote-name origin --remote-branch gh-pages
```

Check the Pages build for that commit, open a deep link and search for
`assert_memory` on the live site. Keep GitHub Actions settings unchanged.

# Built-in authoring guide

Start with `snektest --agent-docs` for a quick start and topic index. Then read
only the topic you need and print a relevant runnable Python example. For
named cases:

```bash
snektest --agent-docs cases
snektest --example parametrize > test_parametrize.py
snektest --collect-only test_parametrize.py
snektest test_parametrize.py
snektest 'test_parametrize.py::test_price[small]'
```

List example names with `snektest --examples`. Use `--example basic` for
assertions, `--example async` for properties, `--example stateful` for
[controlled delivery orders](properties.md#controlled-stateful-testing), and `--example anyio`
for backends. The `schema` and `graphql` examples are templates: install
`snektest[schema]`, supply `openapi.json` or `schema.graphql` respectively in
the working directory, and adapt the tests to a disposable service.

`--llms [TOPIC]` is an alias for `--agent-docs [TOPIC]`. Use `--agent-docs all`
(or `--llms all`) for the quick start and every topic in one Markdown reference.
These informational commands do not collect tests.

## Optional Library Skill

Snektest bundles an official [Library Skill](https://library-skills.io/) for
agents that support project skills. After installing Snektest, opt in from the
project root:

```bash
uvx library-skills install --skill snektest --yes
```

For Claude Code, use this command instead to also install under
`.claude/skills/`:

```bash
uvx library-skills install --skill snektest --yes --claude
```

Installation makes the skill available in `.agents/skills/` (and, with
`--claude`, `.claude/skills/`); it does not guarantee that your agent loads or
invokes it. The installer uses symlinks into the discovered installation;
each checkout needs a compatible environment and symlink support. Recheck
links after replacing the environment or upgrading Snektest. Review the
installed version and skill instructions before trusting them; `uvx` runs an
external installer and `--yes` skips confirmation.

To help agents find the skill, we recommend adding this short pointer to your
project's `AGENTS.md` or `CLAUDE.md`. Adapt the command to your project runner:

> When writing, reviewing, or debugging Snektest tests, consult the `snektest`
> skill. If unavailable, run `uv run snektest --agent-docs`.

Installing Snektest does not edit your project instructions or install a project
skill. The built-in guide and examples work without any agent tooling.

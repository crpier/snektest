"""Exercise the comparison guidance CLIs without launching an author."""

lazy import json
lazy import sys
lazy from pathlib import Path
lazy from typing import Any

lazy from snektest import (
    assert_eq,
    assert_false,
    assert_in,
    assert_isinstance,
    assert_not_in,
    assert_true,
)

lazy from .score import command

ROOT = Path(__file__).resolve().parent
SNEK_SKILL = ".agents/skills/snektest/SKILL.md"
PYTEST_SKILL = ".agents/skills/pytest/SKILL.md"


def _run(cwd: Path, argv: list[str], *, status: int = 0) -> str:
    result = command(cwd, argv, 10.0)
    assert_eq(
        (result["timed_out"], result["exit_code"]),
        (False, status),
        msg=f"{argv}: {result['stderr']}",
    )
    return assert_isinstance(result["stdout" if status in {0, 1} else "stderr"], str)


def _cli(cwd: Path, tool: str, run: Path, *args: str, status: int = 0) -> str:
    return _run(
        cwd,
        [sys.executable, "-B", "-m", f"benchmarks.comparison.{tool}", str(run), *args],
        status=status,
    )


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _modes(cwd: Path, *, classic: bool) -> Path:
    for mode, snek, pytest in (
        ("product", (SNEK_SKILL, SNEK_SKILL), ("GUIDE.md", None)),
        ("matched", (SNEK_SKILL, SNEK_SKILL), (PYTEST_SKILL, PYTEST_SKILL)),
        ("plain", (None, None), (None, None)),
        ("skill-only", (None, SNEK_SKILL), (None, None)),
        ("docs-only", ("GUIDE.md", None), ("GUIDE.md", None)),
    ):
        run = cwd / mode
        _cli(cwd, "stage", run, *(() if mode == "product" else ("--guidance", mode)))
        jobs = json.loads(_read(run / "jobs.json"))
        manifest = json.loads(_read(run / "guidance.json"))
        assert_eq(len(jobs), 36, msg=mode)
        assert_eq((manifest["mode"], manifest["classic"]), (mode, classic), msg=mode)
        for job in jobs:
            folder = run / "work" / job["id"]
            label = f"{mode}/{job['id']}"
            is_snek = job["framework"] == "snektest"
            pointer, skill = snek if is_snek else pytest
            assert_eq(job["guidance"], mode, msg=label)
            assert_true((folder / "GUIDE.md").is_file(), msg=label)
            assert_eq((folder / "snektest").is_file(), is_snek, msg=label)
            assert_eq((folder / "AGENTS.md").is_file(), pointer is not None, msg=label)
            if pointer is not None:
                assert_in(f"`{pointer}`", _read(folder / "AGENTS.md"), msg=label)
            assert_eq(
                {
                    p.relative_to(folder).as_posix()
                    for p in folder.glob(".agents/**/SKILL.md")
                },
                {skill} if skill else set(),
                msg=label,
            )
            record = manifest["jobs"][job["id"]]
            source = (
                ("official" if is_snek and not classic else "benchmark-authored")
                if skill
                else None
            )
            assert_eq(
                (record["skill_available"], record["skill_source"]),
                (skill is not None, source),
                msg=label,
            )
    return cwd / "product"


def _snapshot(cwd: Path, folder: Path, *, classic: bool) -> None:
    shim = str(folder / "snektest")
    actions = [("--agent-docs",), ("--examples",), ("--example", "basic")]
    if not classic:
        actions.extend([("--agent-docs", "cli"), ("--agent-docs", "all")])
    for args in actions:
        candidate = _run(cwd, [sys.executable, "-B", "-m", "snektest", *args])
        assert_true(bool(candidate.strip()), msg=f"empty candidate output: {args}")
        assert_eq(_run(cwd, [shim, *args]), candidate, msg=f"frozen guidance: {args}")
    for args in (
        ("--unknown",),
        ("--examples", "extra"),
        ("--example", "not-an-example"),
        ("--agent-docs", "../examples/basic"),
        ("--agent-docs", "cli" if classic else "not-a-topic"),
    ):
        _run(cwd, [shim, *args], status=2)


def _report(cwd: Path, run: Path) -> dict[str, Any]:
    return json.loads(_cli(cwd, "report", run, "--json", status=1))


def _telemetry(cwd: Path, run: Path, folder: Path) -> None:
    initial = _report(cwd, run)
    assert_eq(initial["guidance"]["mode"], "product")
    for row in initial["jobs"]:
        assert_eq(row["guidance"]["observed_tool_requests"], None, msg=row["id"])

    private = "synthetic-private-payload-do-not-report"
    calls = [
        {"type": "toolCall", "name": name, "arguments": args}
        for name, args in (
            ("read", {"path": SNEK_SKILL}),
            ("read", {"path": "GUIDE.md"}),
            ("read", {"path": str(folder / "docs/examples/basic.py")}),
            ("bash", {"command": "./snektest --agent-docs"}),
            ("bash", {"command": "./snektest --example basic"}),
            ("read", {"path": private}),
            ("bash", {"command": f"./snektest --examples; echo {private}"}),
        )
    ]
    reply = {
        "id": private,
        "type": "message",
        "timestamp": "2026-01-01T00:00:01Z",
        "message": {"role": "assistant", "stopReason": "toolUse", "content": calls},
    }
    session = cwd / "synthetic.jsonl"
    session.write_text(
        "\n".join(
            json.dumps(record)
            for record in (
                {"type": "session", "cwd": str(folder)},
                {
                    "type": "message",
                    "timestamp": "2026-01-01T00:00:00Z",
                    "message": {"role": "user", "content": private},
                },
                reply,
                reply,  # Duplicate persisted assistant entry must not double-count.
                {
                    "type": "message",
                    "timestamp": "2026-01-01T00:00:02Z",
                    "message": {
                        "role": "assistant",
                        "stopReason": "stop",
                        "content": [{"type": "text", "text": private}],
                    },
                },
            )
        )
        + "\n",
        encoding="utf-8",
    )
    _cli(cwd, "usage", run, "--session", f"{folder.name}={session}")
    usage = _read(run / "usage.json")
    after = _report(cwd, run)
    assert_eq(after["guidance"], initial["guidance"])
    assert_eq(after["overall"], initial["overall"])
    expected = dict.fromkeys(
        ("skill_read", "docs_read", "examples_read", "docs_cli", "examples_cli"), 1
    )
    for row in after["jobs"]:
        assert_eq(
            row["guidance"]["observed_tool_requests"],
            expected if row["id"] == folder.name else None,
            msg=row["id"],
        )
    for payload in (usage, json.dumps(after)):
        for secret in (
            private,
            str(session),
            str(folder),
            "./snektest --example basic",
        ):
            assert_not_in(secret, payload)


def _drift(cwd: Path, run: Path, folder: Path) -> None:
    # Authored output is allowed; an unexpected staged input or even a
    # one-byte change to an existing staged file must invalidate provenance.
    (folder / "test_solution.py").write_text(
        "# synthetic submission\n", encoding="utf-8"
    )
    (folder / ".attempt1").mkdir()
    _report(cwd, run)
    extra = folder / "unexpected.md"
    extra.touch()
    assert_in("staged guidance drift", _cli(cwd, "report", run, "--json", status=2))
    extra.unlink()
    guide = folder / "docs/agent-docs/quick-start.md"
    guide.write_bytes(guide.read_bytes() + b"\n")
    # The shim serves the staged file, not live CLI output from the checkout.
    assert_eq(_run(cwd, [str(folder / "snektest"), "--agent-docs"]), _read(guide))
    assert_in("staged guidance drift", _cli(cwd, "score", run, folder.name, status=2))
    assert_false((run / "scores").exists())
    assert_in("staged guidance drift", _cli(cwd, "report", run, "--json", status=2))


def _legacy(cwd: Path, *, classic: bool) -> None:
    frozen = cwd / "frozen"
    for args in (("--frozen",), ("--frozen", "--first")):
        assert_in(
            "--guidance applies only to fresh staging",
            _cli(cwd, "stage", frozen, *args, "--guidance", "product", status=2),
        )
        assert_false(frozen.exists())
    if classic:
        assert_in(
            "requires a Snektest redesign",
            _cli(cwd, "stage", frozen, "--frozen", status=2),
        )
        return
    baseline = ROOT / "baseline"
    history = json.loads(_read(baseline / "checks.json"))
    for first in (False, True):
        run = cwd / ("frozen-first" if first else "frozen")
        _cli(cwd, "stage", run, "--frozen", *(("--first",) if first else ()))
        for name in ("jobs.json", "usage.json"):
            assert_eq(
                (run / name).read_bytes(), (baseline / name).read_bytes(), msg=name
            )
        assert_eq((run / "prompt.txt").read_bytes(), (ROOT / "prompt.txt").read_bytes())
        assert_false((run / "guidance.json").exists())
        for job, statuses in history.items():
            workspace = run / "work" / job
            for fresh_only in ("AGENTS.md", ".agents", "docs", "snektest"):
                assert_false(
                    (workspace / fresh_only).exists(), msg=f"{job}/{fresh_only}"
                )
            count = 1 if first else len(statuses)
            assert_eq(len(list(workspace.glob(".attempt*"))), count, msg=job)
            for i, status in enumerate(statuses[:count], 1):
                attempt = workspace / f".attempt{i}"
                assert_eq(_read(attempt / "status"), f"{status}\n", msg=job)
                assert_eq(
                    (attempt / "source.txt").read_bytes(),
                    (baseline / job / f"attempt{i}.py.txt").read_bytes(),
                    msg=job,
                )
            assert_eq(
                (workspace / "test_solution.py").read_bytes(),
                (baseline / job / f"attempt{count}.py.txt").read_bytes(),
                msg=job,
            )
        report = _report(cwd, run)
        assert_not_in("guidance", report)
        for row in report["jobs"]:
            assert_not_in("guidance", row)


def guidance_checks(cwd: Path, *, classic: bool) -> None:
    run = _modes(cwd, classic=classic)
    folder = run / "work/job01"
    _snapshot(cwd, folder, classic=classic)
    _telemetry(cwd, run, folder)
    _drift(cwd, run, folder)
    _legacy(cwd, classic=classic)
    print(
        "Guidance CLI: five fresh modes, offline docs, request privacy, drift and frozen compatibility."
    )

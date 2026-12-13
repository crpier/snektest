"""Stage the case-maintenance benchmark and its literal-row navigation prototype."""

lazy import argparse
lazy import ast
lazy import itertools
lazy import json
lazy import random
lazy import shlex
lazy import shutil
lazy import sys
lazy from pathlib import Path

lazy from pydantic import BaseModel, TypeAdapter

lazy from ._author_guidance import AuthorGuidance
lazy from .prepare import CONFIG, MODELS, ROOT, invoke

STUDY = ROOT / "maintenance"
LAYOUTS = ("below", "table", "record")
TASKS = ("fee", "access")
TOOLS = ("plain", "links")
TEST = "test_rules.py"
SUBJECT = "subject.py"
type Value = str | int | bool
type Row = tuple[str, str, int | bool, bool, bool]
type Job = tuple[str, str, str, str]
type Entries = dict[str, tuple[int, int, list[Value]]]
ROTATION = 4


class Call(BaseModel):
    mode: str
    args: list[str]
    time: float
    files: dict[str, str]
    exit: int


def jobs() -> list[Job]:
    rng = random.Random(93017)
    blocks = list(itertools.product(TASKS, TOOLS, MODELS))
    rng.shuffle(blocks)
    return [
        (t, u, m, layout)
        for t, u, m in blocks
        for layout in rng.sample(LAYOUTS, len(LAYOUTS))
    ]


def expected(fn: str, values: list[Value]) -> Value:
    zone, n, member, rush = values
    if fn in ("view", "edit", "remove"):
        if fn == "view":
            return zone != "guest" or bool(n)
        if fn == "edit":
            return not member and (
                zone == "admin" or (zone == "editor" and bool(n) and not rush)
            )
        return zone == "admin" and bool(member)
    base = {"near": 450, "far": 800, "island": 1200}[str(zone)]
    if fn == "pickup":
        return 150 if rush and not member else 0
    if fn == "returns":
        return 0 if member else base
    waive = zone != "island" and int(n) >= (5000 if member else 7500)
    return (0 if waive else base) + (300 if rush else 0)


def target(task: str) -> str:
    name = "test_shipping[workday]" if task == "fee" else "test_edit[team copy]"
    return f"{TEST}::{name}"


NEW = f"{TEST}::test_shipping[guest rush floor]"


def render(task: str, layout: str) -> str:
    fee = task == "fee"
    names = ("pickup", "shipping", "returns") if fee else ("view", "edit", "remove")
    fields = (
        ("zone", "cents", "member", "rush", "expected")
        if fee
        else ("role", "own", "archived", "locked", "expected")
    )
    types = (
        ("str", "int", "bool", "bool", "int")
        if fee
        else ("str", "bool", "bool", "bool", "bool")
    )
    record = "Order" if fee else "Access"
    below = layout == "below"
    named = layout == "record"
    imports = "from direct import cases" if below else "from rows import cases, row"
    source = f"from snektest import assert_eq\nfrom subject import {', '.join(names)}\n{imports}\n"
    params = [f"{k}: {v}" for k, v in zip(fields, types, strict=True)]
    if named:
        source = (
            "from typing import NamedTuple\n"
            + source
            + f"\n\nclass {record}(NamedTuple):\n"
            + "".join(f"    {p}\n" for p in params)
        )
    data = TypeAdapter(list[Row]).validate_json(
        (STUDY / task / "rows.json").read_bytes(), strict=True
    )
    for i, fn in enumerate(names):
        cases = []
        shift = (i - 1) * ROTATION
        for key, a, b, c, d in data[shift:] + data[:shift]:
            values: list[Value] = [a, b, c, d]
            values.append(expected(fn, values))
            args = ", ".join(
                f"{k}={v!r}" if named or (below and k in fields[2:]) else repr(v)
                for k, v in zip(fields, values, strict=True)
            )
            if named:
                args = f"{record}({args})"
            call = f"test_{fn}.case" if below else "row"
            cases.append(f"{call}({key!r}, {args})")
        dec = "@cases" if below else "@cases(\n" + ",\n".join(cases) + ",\n)"
        sig = "item: " + record if named else ", ".join(params)
        args = ", ".join(("item." if named else "") + k for k in fields[:-1])
        result = "item.expected" if named else "expected"
        source += f"\n\n{dec}\ndef test_{fn}({sig}) -> None:\n    actual = {fn}({args})\n    assert_eq(actual, {result})\n"
        if below:
            source += "\n\n" + "\n".join(cases) + "\n"
    return source


def literal_calls(source: str) -> list[tuple[str, ast.Call]]:
    calls = []
    for node in ast.parse(source).body:
        if isinstance(node, ast.FunctionDef):
            for dec in node.decorator_list:
                if isinstance(dec, ast.Call):
                    calls.extend(
                        (node.name, row)
                        for row in dec.args
                        if isinstance(row, ast.Call)
                    )
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            f = node.value.func
            if (
                isinstance(f, ast.Attribute)
                and f.attr == "case"
                and isinstance(f.value, ast.Name)
            ):
                calls.append((f.value.id, node.value))
    return calls


def entries(source: str) -> Entries:
    result: Entries = {}
    for test, call in literal_calls(source):
        key = ast.literal_eval(call.args[0])
        args = call.args[1:]
        kwargs = call.keywords
        if len(args) == 1 and isinstance(args[0], ast.Call):
            kwargs = args[0].keywords
            args = args[0].args
        fields = (
            ("zone", "cents", "member", "rush", "expected")
            if test in {"test_pickup", "test_shipping", "test_returns"}
            else ("role", "own", "archived", "locked", "expected")
        )
        by_name = {k.arg: k.value for k in kwargs}
        values = [ast.literal_eval(v) for v in args] + [
            ast.literal_eval(by_name[k]) for k in fields[len(args) :]
        ]
        selector = f"{TEST}::{test}[{key}]"
        if selector in result:
            raise ValueError(selector)
        result[selector] = call.lineno, call.end_lineno or call.lineno, values
    return result


def setup(folder: Path, task: str, tool: str, layout: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("_cases.py", "direct.py", "direct.pyi"):
        shutil.copyfile(ROOT / "frameworks" / f"{name}.txt", folder / name)
    for name in ("rows.py", "rows.pyi", "launcher.py"):
        shutil.copyfile(STUDY / f"{name}.txt", folder / name)
    if tool == "links":
        (folder / ".links").touch()
    (folder / "pyproject.toml").write_text(CONFIG)
    (folder / TEST).write_text(render(task, layout))
    shutil.copyfile(STUDY / task / "subject.py.txt", folder / SUBJECT)
    ruff = str(Path(sys.executable).with_name("ruff"))
    rc, out = invoke(folder, folder, [ruff, "format", TEST])
    if rc:
        raise RuntimeError(out)
    for mode in ("start", "snek", "check"):
        path = folder / mode
        path.write_text(
            f'#!/bin/sh\nexport PYTHONDONTWRITEBYTECODE=1\nexec {shlex.quote(sys.executable)} launcher.py {mode} "$@"\n'
        )
        path.chmod(0o700)


def ticket(folder: Path, task: str, tool: str) -> str:
    guide = (STUDY / "guide.md").read_text()
    if tool == "links":
        guide += "\nYou can also run ./snek test_rules.py:LINE for any line in a literal row.\n"
    problem = (STUDY / task / "ticket.md").read_text()
    if task == "fee":
        rc, out = invoke(folder, folder, ["./snek", TEST])
        if rc != 1 or target(task) not in out:
            raise RuntimeError(out)
        problem += "\nCI failure:\n" + out[out.index("=== FAILURES") :].replace(
            str(folder), "."
        )
        (folder / ".calls.jsonl").unlink()
    return guide + "\n" + problem


def stage(work: Path, *, historical: bool = False) -> None:
    work.mkdir(parents=True, exist_ok=False)
    guidance = AuthorGuidance(work, historical=historical)
    prompt = (STUDY / "author.md").read_text()
    prompts = []
    for i, (task, tool, model, layout) in enumerate(jobs()):
        folder = work / f"job{i:02}"
        setup(folder, task, tool, layout)
        (folder / "TICKET.md").write_text(ticket(folder, task, tool))
        prompts.append(
            {
                "id": folder.name,
                "model": MODELS[model],
                "task": guidance.task(
                    folder,
                    f"maintenance-{layout}",
                    prompt.format(folder=folder),
                    reference="TICKET.md",
                ),
            }
        )
    guidance.record()
    (work / "jobs.json").write_text(json.dumps(prompts, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument(
        "--historical", action="store_true", help="use original author guidance"
    )
    opt = parser.parse_args()
    stage(Path(opt.work).resolve(), historical=opt.historical)


if __name__ == "__main__":
    main()

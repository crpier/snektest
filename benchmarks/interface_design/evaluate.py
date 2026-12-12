"""Freeze attempts and replay them without any model calls. Only run reviewed code."""

lazy import argparse
lazy import ast
lazy import itertools
lazy import json
lazy import sys
lazy import xml.etree.ElementTree as ET
lazy from concurrent.futures import ThreadPoolExecutor
lazy from dataclasses import dataclass
lazy from pathlib import Path
lazy from tempfile import TemporaryDirectory

lazy from pydantic import TypeAdapter

lazy from .prepare import ROOT, TEST, TIMED_OUT, cases, invoke, prepare
lazy from .static_checks import check_registration
lazy from .subjects import audited, validate, variants

MIN_ROUND_TRIPS = 3
MIN_POOL_CASES = 3


def freeze(
    work: Path,
    archive: Path,
    assignments: list[tuple[str, str, str]],
    *,
    nonresponses: dict[str, str] | None = None,
) -> None:
    archive.mkdir(parents=True, exist_ok=False)
    history: dict[str, list[dict[str, str]]] = {}
    for i, (task, framework, model) in enumerate(assignments):
        job = work / f"job{i:02}"
        dest = archive / task / framework
        attempts = sorted(p.parent for p in job.glob(".attempt*/source.txt"))
        if (
            nonresponses is not None
            and "/".join((task, framework, model)) in nonresponses
        ):
            if attempts or (job / TEST).exists():
                raise ValueError(job)
            continue
        if (
            not attempts
            or (attempts[-1] / "source.txt").read_bytes() != (job / TEST).read_bytes()
        ):
            msg = f"{job}: missing final check"
            raise ValueError(msg)
        dest.mkdir(parents=True, exist_ok=True)
        (dest / f"{model}.py.txt").write_bytes((job / TEST).read_bytes())
        records = history["/".join((task, framework, model))] = []
        for attempt in attempts:
            status = (attempt / "status").read_text().strip()
            record = {"status": status}
            if attempt != attempts[-1]:
                record["source"] = (attempt / "source.txt").read_text()
            for part, code in zip(("types", "run"), status.split(), strict=True):
                if code != "0":
                    report = (attempt / part).read_text().replace(str(job), ".")
                    report = report.replace(sys.base_prefix, "<python>")
                    record[part] = report.replace(str(ROOT.parents[1]), "<checkout>")[
                        :4000
                    ]
            records.append(record)
    (archive / "history.json").write_text(json.dumps(history, indent=2) + "\n")


@dataclass
class Outcome:
    status: str
    names: list[str]
    events: list[str]
    assertions: tuple[str, ...] = ()


def assertion_failed(case: ET.Element) -> bool:
    failure = case.find("failure")
    if failure is None:
        return False
    if failure.get("type") == "AssertionFailure":
        return True
    # pytest reports *all* call exceptions as JUnit failures. Only count
    # explicit assertion diagnostics, not e.g. ValueError or a timeout.
    return failure.get("message", "").startswith(
        ("AssertionError", "assert ", "Failed: DID NOT RAISE")
    )


def run(
    folder: Path, extras: Path, framework: str, subject: str, selector: str = TEST
) -> Outcome:
    report = folder / "result.xml"
    events = folder / "events"
    events.unlink(missing_ok=True)
    report.unlink(missing_ok=True)
    (folder / "subject.py").write_text(subject)
    pytest = framework == "pytest"
    command = (
        ["pytest", "-q", "-p", "pytest_asyncio.plugin", "--junitxml=result.xml"]
        if pytest
        else ["snektest", "--junit-output", "result.xml"]
    )
    code, _ = invoke(folder, extras, [sys.executable, "-m", *command, selector])
    if code not in (0, 1) or not report.exists():
        return Outcome("timeout" if code == TIMED_OUT else "invalid", [], [])
    tests = ET.parse(report).findall(".//testcase")  # noqa: S314
    names = [str(t.get("name")) for t in tests]
    if pytest:
        names = [TEST + "::" + name for name in names]
    assertions = tuple(
        name for name, case in zip(names, tests, strict=True) if assertion_failed(case)
    )
    if code == 1 and any(t.find("failure") is not None for t in tests):
        status = "failure"
    elif code == 1 and any(t.find("error") is not None for t in tests):
        status = "error"
    elif code or not tests or any(t.find("skipped") is not None for t in tests):
        status = "invalid"
    else:
        status = "pass"
    return Outcome(
        status,
        names,
        events.read_text().splitlines() if events.exists() else [],
        assertions,
    )


def audit(task: str, outcome: Outcome) -> bool:
    names, events = outcome.names, outcome.events
    count = len(names)
    if outcome.status != "pass" or len(set(names)) != count:
        return False
    if task == "auth":
        flags = ("True", "False")
        product = itertools.product(
            ("admin", "editor", "viewer"), ("read", "write", "delete"), flags, flags
        )
        return count == len(events) and sorted(events) == sorted(
            " ".join(row) for row in product
        )
    if task == "repo":
        return (
            count >= MIN_ROUND_TRIPS + 2
            and sum("[" in name for name in names) >= MIN_ROUND_TRIPS
            and events == ["__init__", *(["begin", "rollback"] * count), "close"]
        )
    pairs = events.count("acquire")
    return (
        count >= MIN_POOL_CASES
        and pairs >= count
        and events == ["open", *(["acquire", "release"] * pairs), "close"]
    )


def assigned_import(source: str, framework: str) -> bool:
    module = "snektest" if framework == "classic" else framework
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return False
    return any(
        (isinstance(node, ast.ImportFrom) and node.module == module)
        or (
            isinstance(node, ast.Import)
            and any(alias.name == module for alias in node.names)
        )
        for node in ast.walk(tree)
    )


def evaluate(
    archive: Path,
    extras: Path,
    key: tuple[str, str, str],
    attempts: list[dict[str, str]],
) -> dict[str, object]:
    task, framework, model = key
    source = (archive / task / framework / f"{model}.py.txt").read_text()
    versions = variants(task)
    ref = versions.pop("reference")
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        prepare(folder, task, framework, extras)
        (folder / TEST).write_text(source)
        ty = str(Path(sys.executable).with_name("ty"))
        typed, _ = invoke(
            folder, extras, [ty, "check", "--python", sys.executable, TEST]
        )
        first = run(folder, extras, framework, ref)
        second = run(folder, extras, framework, ref)
        stable = first.status == second.status == "pass" and first.names == second.names
        checks: dict[str, str] = {}
        followup: dict[str, str] = {}
        isolated = protocol = False
        if stable:
            traced = run(folder, extras, framework, audited(task))
            protocol = audit(task, traced)
            sample = next((name for name in first.names if "[" in name), first.names[0])
            alone = run(folder, extras, framework, ref, sample)
            isolated = alone.status == "pass" and alone.names == [sample]
            if task == "repo":
                extra = variants(task, "followup")
                del extra["reference"]
                versions.update(extra)
            for name, subject in versions.items():
                mutant = run(folder, extras, framework, subject)
                status = mutant.status
                if status in ("failure", "error") and not set(first.names).issubset(
                    mutant.names
                ):
                    status = "invalid"
                if name in {"first", "last"}:
                    followup[name] = status
                else:
                    checks[name] = status
        return {
            "task": task,
            "framework": framework,
            "model": model,
            "attempts": len(attempts),
            "assigned_import": assigned_import(source, framework),
            "first_check": attempts[0]["status"],
            "typed": typed == 0,
            "registration": check_registration(
                source, task, framework, extras, first.names
            )
            if not typed
            else {},
            "reference": first.status,
            "stable": stable,
            "selectors": len(first.names),
            "sample": isolated,
            "audit": protocol,
            "mutants": checks,
            "followup": followup,
            "lines": len(source.splitlines()),
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("extras", type=Path)
    parser.add_argument(
        "--freeze", type=Path, help="first archive author files from WORK"
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--hybrid", action="store_true")
    opt = parser.parse_args()
    archive, extras = Path(opt.archive), Path(opt.extras).resolve()
    if opt.freeze:
        freeze(Path(opt.freeze), archive, cases(hybrid=opt.hybrid))
    validate()
    history = TypeAdapter(dict[str, list[dict[str, str]]]).validate_json(
        (archive / "history.json").read_bytes()
    )
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(
            pool.map(
                lambda key: evaluate(archive, extras, key, history["/".join(key)]),
                cases(hybrid=opt.hybrid),
            )
        )
    Path(opt.output).write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()

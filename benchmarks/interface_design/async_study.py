"""Staging and isolated behavioral measurements for the asyncio interface study."""

lazy import argparse
lazy import itertools
lazy import json
lazy import random
lazy import shutil
lazy import sys
lazy from concurrent.futures import ThreadPoolExecutor
lazy from dataclasses import asdict, dataclass
lazy from pathlib import Path
lazy from tempfile import TemporaryDirectory
lazy from typing import Literal

lazy from pydantic import TypeAdapter, ValidationError

lazy from ._author_guidance import AuthorGuidance
lazy from .evaluate import assigned_import, freeze
lazy from .group_check import Report
lazy from .prepare import MODELS, ROOT, SCENARIOS, TEST, TIMED_OUT, invoke, prepare
lazy from .static_checks import diagnostic
lazy from .subjects import variants

STUDY = ROOT / "concurrency"
TASKS = ("mailbox", "ticker", "rwlock", "flight")
ARMS = ("baseline", "example", "managed", "behavior")
MIN_CASES = 2
type Key = tuple[str, str, str]


def assignments() -> list[Key]:
    rng = random.Random(48016)
    blocks = list(itertools.product(TASKS, MODELS))
    rng.shuffle(blocks)
    return [
        (task, arm, model)
        for task, model in blocks
        for arm in rng.sample(ARMS, len(ARMS))
    ]


def setup(folder: Path, task: str, arm: str) -> None:
    prepare(folder, task, "classic", folder)
    guide = (STUDY / "base.md").read_text()
    if arm != "baseline":
        guide += "\n" + (STUDY / f"{arm}.md").read_text()
    (folder / "GUIDE.md").write_text(guide)
    if arm in {"managed", "behavior"}:
        helpers = STUDY / "helpers"
        shutil.copyfile(helpers / "_managed.py.txt", folder / "_managed.py")
        shutil.copyfile(helpers / f"{arm}.py.txt", folder / "probe.py")


def stage(work: Path, *, historical: bool = False) -> None:
    work.mkdir(parents=True, exist_ok=False)
    guidance = AuthorGuidance(work, historical=historical)
    prompt = (ROOT / "prompts/author.md").read_text()
    jobs = []
    for i, (task, arm, model) in enumerate(assignments()):
        folder = work / f"job{i:02}"
        setup(folder, task, arm)
        jobs.append(
            {
                "id": folder.name,
                "model": MODELS[model],
                "task": guidance.task(
                    folder, f"async-{arm}", prompt.format(folder=folder)
                ),
            }
        )
    guidance.record()
    (work / "jobs.json").write_text(json.dumps(jobs, indent=2))


@dataclass(frozen=True)
class Observation:
    status: str
    names: tuple[str, ...]
    reached: bool


def observe(folder: Path, subject: str, selector: str = TEST) -> Observation:
    (folder / "subject.py").write_text(subject)
    hits = folder / "hits"
    hits.unlink(missing_ok=True)
    code, out = invoke(
        folder, folder, [sys.executable, "-m", "snektest", "--json-output", selector]
    )
    reached = hits.exists()
    if code not in (0, 1):
        return Observation("timeout" if code == TIMED_OUT else "invalid", (), reached)
    try:
        cases = Report.model_validate_json(out).tests
    except ValidationError:
        return Observation("invalid", (), reached)
    names = tuple(c.name for c in cases)
    status = "error"
    if code == 0 and names and all(c.status == "passed" for c in cases):
        status = "pass"
    elif code == 1 and len(cases) == 1:
        case = cases[0]
        if (
            case.status in {"failed", "error"}
            and case.exception
            and case.exception.only_assertions()
        ):
            status = "group" if case.exception.exceptions else "assertion"
    return Observation(status, names, reached)


def extra_subject(task: str) -> dict[str, str]:
    extra = variants(task, "extra")
    del extra["reference"]
    return extra


def check_classification() -> None:
    expected = {
        "direct": "assertion",
        "nested": "group",
        "mixed": "error",
        "clipped": "error",
        "timeout": "error",
        "teardown": "error",
    }
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        setup(folder, "mailbox", "baseline")
        body = (STUDY / "classification.py.txt").read_text()
        if diagnostic(folder, folder, body) != "accepted":
            raise RuntimeError(STUDY / "classification.py.txt")
        for name, status in expected.items():
            selector = f"{TEST}::test_{name}"
            actual = observe(folder, "", selector)
            if actual != Observation(status, (selector,), reached=False):
                raise RuntimeError(name, actual)


def check_examples() -> None:
    for arm, helper, result in (
        ("example", "", "job"),
        ("managed", "test_task", "job.result()"),
        ("behavior", "assert_blocked", "job.completes()"),
    ):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            setup(folder, "mailbox", arm)
            header = f"from probe import {helper}\n" if helper else ""
            printer = (STUDY / "printer.py.txt").read_text()
            example = (STUDY / f"{arm}.md").read_text().rsplit("\n\n", 1)[1]
            source = header + printer + example
            if (
                diagnostic(folder, folder, source) != "accepted"
                or observe(folder, "").status != "pass"
            ):
                raise RuntimeError(arm)
            # If the helper erases the result to Any, the incompatible call passes.
            negative = source.replace(
                f'assert_eq(await {result}, "printed")',
                f"expect_number(await {result})",
            )
            negative += "\n\ndef expect_number(value: int) -> None:\n    pass\n"
            if diagnostic(folder, folder, negative) != "invalid-argument-type":
                raise RuntimeError(arm, "result type")


def controls() -> None:
    check_classification()
    check_examples()
    for task in TASKS:
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            setup(folder, task, "baseline")
            body = (SCENARIOS / task / "positive.py.txt").read_text()
            if diagnostic(folder, folder, body) != "accepted":
                raise RuntimeError(task)
            subjects = variants(task, "oracles")
            clean = observe(folder, subjects.pop("reference"))
            if clean.status != "pass" or len(clean.names) != 1:
                raise RuntimeError(task, clean)
            subjects.update(extra_subject(task))
            for name, source in subjects.items():
                changed = observe(folder, source, clean.names[0])
                if (
                    changed.names != clean.names
                    or not changed.reached
                    or changed.status not in {"group", "assertion"}
                ):
                    raise RuntimeError(task, name, changed)
            print(f"{task}: verified {len(subjects)} faults")


def probe(folder: Path, subject: str, selectors: tuple[str, ...]) -> dict[str, object]:
    observations = []
    for selector in selectors:
        result = observe(folder, subject, selector)
        observations.append(asdict(result))
        if (
            result.names == (selector,)
            and result.reached
            and result.status in {"assertion", "group"}
        ):
            return {"witness": selector, "observations": observations}
    return {"witness": None, "observations": observations}


def measure(key: Key, archive: Path, first_check: str) -> dict[str, object]:
    task, arm, model = key
    program = (archive / task / arm / f"{model}.py.txt").read_text()
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        setup(folder, task, arm)
        return measure_suite(folder, key, program, first_check, supplement="extra")


def discover(folder: Path, source: str, selectors: tuple[str, ...]) -> Observation:
    """Collect a clean, isolated witness without enabling the state change."""
    for selector in selectors:
        observation = observe(folder, source, selector)
        if observation.status != "pass" or observation.names != (selector,):
            msg = "trace changed reference behavior"
            raise RuntimeError(msg, observation)
        if observation.reached:
            return observation
    return Observation("pass", selectors, reached=False)


def measure_suite(
    folder: Path,
    key: Key,
    program: str,
    first_check: str,
    *,
    supplement: Literal["extra", "trace"] | None = None,
) -> dict[str, object]:
    task, arm, model = key
    typed = diagnostic(folder, folder, program)
    (folder / TEST).write_text(program)
    subjects = variants(task, "oracles")
    original = subjects.pop("reference")
    first = observe(folder, original)
    second = observe(folder, original)
    stable = (
        first == second
        and first.status == "pass"
        and len(first.names) == len(set(first.names)) >= MIN_CASES
    )
    valid = stable and all(
        observe(folder, original, selector)
        == Observation("pass", (selector,), reached=False)
        for selector in first.names
    )
    discovery = {}
    if supplement == "trace" and valid:
        discovery = {
            name: asdict(discover(folder, source, first.names))
            for name, source in variants(task, "oracles", activate=False).items()
            if name != "reference"
        }
    faults = (
        {name: probe(folder, source, first.names) for name, source in subjects.items()}
        if valid
        else {}
    )
    return {
        "task": task,
        "arm": arm,
        "model": model,
        "first_check": first_check,
        "ty": typed,
        "reference": [first.status, second.status],
        "valid": valid,
        "helper_import": assigned_import(program, "probe"),
        "lines": len(program.splitlines()),
        "cases": len(first.names),
        "faults": faults,
        **({"discovery": discovery} if supplement == "trace" else {}),
        "exploratory": {
            name: probe(folder, source, first.names)
            for name, source in extra_subject(task).items()
        }
        if valid and supplement == "extra"
        else {},
        "score": sum(v["witness"] is not None for v in faults.values()),
    }


def replay(archive: Path, output: Path) -> None:
    controls()
    history = TypeAdapter(dict[str, list[dict[str, str]]]).validate_json(
        (archive / "history.json").read_bytes()
    )
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(
            pool.map(
                lambda key: measure(key, archive, history["/".join(key)][0]["status"]),
                assignments(),
            )
        )
    output.write_text(json.dumps(results, indent=2) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("stage", "freeze", "replay", "controls"))
    parser.add_argument("path", type=Path, nargs="?")
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--historical", action="store_true", help="use original author guidance"
    )
    opt = parser.parse_args()
    if opt.action == "controls":
        controls()
        return
    if opt.path is None:
        parser.error("expected a directory")
    path = Path(opt.path).resolve()
    if opt.action == "stage":
        stage(path, historical=opt.historical)
    elif opt.output is None:
        parser.error("missing --output")
    elif opt.action == "freeze":
        freeze(path, Path(opt.output), assignments())
    else:
        replay(path, Path(opt.output))


if __name__ == "__main__":
    main()

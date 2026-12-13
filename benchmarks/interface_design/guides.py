"""Paired guide experiment. Stage isolated consumer folders, then freeze and score."""

lazy import argparse
lazy import itertools
lazy import json
lazy import math
lazy import random
lazy from concurrent.futures import ThreadPoolExecutor
lazy from dataclasses import dataclass
lazy from pathlib import Path
lazy from tempfile import TemporaryDirectory

lazy from pydantic import TypeAdapter

lazy from ._author_guidance import AuthorGuidance
lazy from .evaluate import assigned_import, audit, freeze, run
lazy from .evidence import Trial, calibration
lazy from .prepare import MODELS, ROOT, TEST, prepare
lazy from .static_checks import diagnostic
lazy from .subjects import audited, validate, variants

STUDY = ROOT / "guidance"
SEED = 26042
ARMS = ("standard", "behavior")


@dataclass(frozen=True)
class Job:
    task: str
    framework: str
    model: str
    arm: str

    def key(self) -> tuple[str, str, str]:
        return self.task, self.framework, f"{self.model}-{self.arm}"


def assignments() -> list[Job]:
    randomizer = random.Random(SEED)
    pairs = list(
        itertools.product(("repo", "pool"), ("classic", "plan", "hybrid"), MODELS)
    )
    randomizer.shuffle(pairs)
    jobs = []
    for task, framework, model in pairs:
        arms = list(ARMS)
        randomizer.shuffle(arms)
        jobs.extend(Job(task, framework, model, arm) for arm in arms)
    return jobs


def stage(work: Path, extras: Path, *, historical: bool = False) -> None:
    work.mkdir(parents=True, exist_ok=False)
    guidance = AuthorGuidance(work, historical=historical)
    prompt = (ROOT / "prompts/author.md").read_text()
    jobs = []
    for i, job in enumerate(assignments()):
        folder = work / f"job{i:02}"
        prepare(folder, job.task, job.framework, extras)
        example = (STUDY / f"{job.arm}.md").read_text()
        with (folder / "GUIDE.md").open("a") as guide:
            guide.write("\n" + example)
        jobs.append(
            {
                "id": folder.name,
                "model": MODELS[job.model],
                "task": guidance.task(
                    folder, job.framework, prompt.format(folder=folder)
                ),
            }
        )
    guidance.record()
    (work / "jobs.json").write_text(json.dumps(jobs, indent=2))


def measure(
    job: Job, archive: Path, extras: Path, first_check: str
) -> dict[str, object]:
    task, framework, name = job.key()
    source = (archive / task / framework / f"{name}.py.txt").read_text()
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        prepare(folder, task, framework, extras)
        typed = diagnostic(folder, extras, source)
        (folder / TEST).write_text(source)
        faults = variants(task, "recovery" if task == "repo" else "oracles")
        original = faults.pop("reference")
        runs = [run(folder, extras, framework, original) for _ in range(2)]
        stable = all(r.status == "pass" and r.names == runs[0].names for r in runs)
        traced = run(folder, extras, framework, audited(task)) if stable else None
        valid = (
            traced is not None
            and audit(task, traced)
            and runs[0].names == traced.names
            and assigned_import(source, framework)
        )
        checks = {}
        if valid:
            trial = Trial(folder, extras, framework, original)
            for fault, changed in faults.items():
                if task == "repo" or fault.startswith("spare_on_"):
                    checks[fault] = trial.probe(changed, runs[0])
        return {
            "task": task,
            "framework": framework,
            "model": job.model,
            "arm": job.arm,
            "first_check": first_check,
            "lines": len(source.splitlines()),
            "ty": typed,
            "reference": [r.status for r in runs],
            "valid": valid,
            "checks": checks,
            "score": sum(c["signal"] == "assertion" for c in checks.values()),
        }


def compare(scores: list[tuple[int, int]]) -> dict[str, int | float]:
    wins = sum(after > before for before, after in scores)
    losses = sum(after < before for before, after in scores)
    n = wins + losses
    tail = sum(math.comb(n, k) for k in range(min(wins, losses) + 1))
    return {
        "standard": sum(before for before, _ in scores),
        "behavior": sum(after for _, after in scores),
        "wins": wins,
        "ties": len(scores) - n,
        "losses": losses,
        "sign_test": min(1.0, 2 * tail / 2**n),
    }


def replay(archive: Path, extras: Path, output: Path) -> None:
    validate()
    calibration(extras)
    history = TypeAdapter(dict[str, list[dict[str, str]]]).validate_json(
        (archive / "history.json").read_bytes()
    )
    jobs = assignments()
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(
            pool.map(
                lambda j: measure(
                    j, archive, extras, history["/".join(j.key())][0]["status"]
                ),
                jobs,
            )
        )
    scores = []
    matched = []
    for left, right in itertools.batched(results, 2, strict=True):
        standard, behavior = (
            (left, right) if left["arm"] == "standard" else (right, left)
        )
        a, b = standard["score"], behavior["score"]
        if not isinstance(a, int) or not isinstance(b, int):
            raise TypeError
        scores.append((a, b))
        if left["valid"] and right["valid"]:
            matched.append((a, b))
    summary = {"all": compare(scores), "both_valid": compare(matched)}
    print(json.dumps(summary, indent=2))
    output.write_text(json.dumps({**summary, "sessions": results}, indent=2) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("stage", "freeze", "replay"))
    parser.add_argument("path", type=Path)
    parser.add_argument("extras", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--historical", action="store_true", help="use original author guidance"
    )
    opt = parser.parse_args()
    path, extras = Path(opt.path).resolve(), Path(opt.extras).resolve()
    if opt.action == "stage":
        stage(path, extras, historical=opt.historical)
    elif opt.output is None:
        parser.error("--output required for freeze or replay")
    elif opt.action == "freeze":
        freeze(path, Path(opt.output), [j.key() for j in assignments()])
    else:
        replay(path, extras, Path(opt.output))


if __name__ == "__main__":
    main()

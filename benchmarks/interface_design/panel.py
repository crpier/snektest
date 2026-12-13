"""Shared staging, replay and matched analysis for repeated author panels."""

lazy import argparse
lazy import itertools
lazy import json
lazy import random
lazy import statistics
lazy from collections import Counter
lazy from collections.abc import Callable
lazy from concurrent.futures import ThreadPoolExecutor
lazy from dataclasses import dataclass
lazy from pathlib import Path
lazy from tempfile import TemporaryDirectory
lazy from typing import Literal

lazy from pydantic import BaseModel, TypeAdapter

lazy from ._author_guidance import AuthorGuidance
lazy from .async_study import Key, measure_suite
lazy from .async_summary import Probe, Submission
lazy from .evaluate import freeze
lazy from .guides import compare
lazy from .prepare import MODELS, ROOT

AUTHORS = {f"{model}-{rep}": name for rep in (1, 2) for model, name in MODELS.items()}


class Results(BaseModel):
    nonresponses: dict[str, str]
    sessions: list[Submission]


def outcome(probe: Probe) -> str:
    if probe.witness is not None:
        return "caught"
    if not any(o.reached for o in probe.observations):
        return "unreached"
    if all(o.status == "pass" for o in probe.observations):
        return "survived"
    return "incidental"


@dataclass(frozen=True)
class Panel:
    description: str
    seed: int
    tasks: tuple[str, ...]
    arms: tuple[str, ...]
    setup: Callable[[Path, str, str], None]
    controls: Callable[[], None]
    comparisons: tuple[tuple[str, str, Literal["score", "discovery"]], ...]
    skill_family: str
    trace: bool = False

    def assignments(self) -> list[Key]:
        rng = random.Random(self.seed)
        blocks = list(itertools.product(self.tasks, AUTHORS))
        rng.shuffle(blocks)
        return [
            (task, arm, author)
            for task, author in blocks
            for arm in rng.sample(self.arms, len(self.arms))
        ]

    def stage(self, work: Path, *, historical: bool = False) -> None:
        work.mkdir(parents=True, exist_ok=False)
        guidance = AuthorGuidance(work, historical=historical)
        prompt = (ROOT / "prompts/author.md").read_text()
        jobs = []
        for i, (task, arm, author) in enumerate(self.assignments()):
            folder = work / f"job{i:02}"
            self.setup(folder, task, arm)
            jobs.append(
                {
                    "id": folder.name,
                    "model": AUTHORS[author],
                    "task": guidance.task(
                        folder,
                        f"{self.skill_family}-{arm}",
                        prompt.format(folder=folder),
                    ),
                }
            )
        guidance.record()
        (work / "jobs.json").write_text(json.dumps(jobs, indent=2))

    def replay(self, archive: Path, output: Path) -> None:
        self.controls()
        history = TypeAdapter(dict[str, list[dict[str, str]]]).validate_json(
            (archive / "history.json").read_bytes()
        )

        missing = TypeAdapter(dict[str, str]).validate_json(
            (archive / "nonresponses.json").read_bytes()
        )
        submitted = [key for key in self.assignments() if "/".join(key) not in missing]
        if set(history) != {"/".join(key) for key in submitted}:
            raise ValueError(archive)

        def measure(key: Key) -> dict[str, object]:
            task, arm, author = key
            source = (archive / task / arm / f"{author}.py.txt").read_text()
            with TemporaryDirectory() as tmp:
                folder = Path(tmp)
                self.setup(folder, task, arm)
                return measure_suite(
                    folder,
                    key,
                    source,
                    history["/".join(key)][0]["status"],
                    supplement="trace" if self.trace else None,
                )

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(measure, submitted))
        output.write_text(
            json.dumps({"nonresponses": missing, "sessions": results}, indent=2) + "\n"
        )
        self.summarize(output)

    def summarize(self, path: Path) -> None:
        report = Results.model_validate_json(path.read_bytes())
        data = report.sessions
        indexed = {(x.task, x.arm, x.model): x for x in data}
        expected = set(self.assignments())
        missing = {"/".join(key) for key in expected - indexed.keys()}
        if (
            missing != report.nonresponses.keys()
            or not indexed.keys() <= expected
            or len(indexed) != len(data)
        ):
            raise ValueError(path)
        blocks = list(itertools.product(self.tasks, AUTHORS))
        complete = [
            (t, a)
            for t, a in blocks
            if all((t, arm, a) in indexed for arm in self.arms)
        ]
        print("subset n first valid typed median_lines all hit detected discovery")
        for label in (
            *self.arms,
            *self.tasks,
            *MODELS,
            "1",
            "2",
            "total",
            *(f"matched-{a}" for a in self.arms),
        ):
            rows = [
                x
                for x in data
                if label in (x.task, x.arm, *x.model.split("-"), "total")
                or (label == f"matched-{x.arm}" and (x.task, x.model) in complete)
            ]
            print(
                label,
                len(rows),
                sum(x.first_check == "0 0" for x in rows),
                sum(x.valid for x in rows),
                sum(x.ty == "accepted" for x in rows),
                statistics.median(x.lines for x in rows) if rows else None,
                sum(x.valid and x.score == len(x.faults) for x in rows),
                sum(
                    any(o.reached for o in p.observations)
                    for x in rows
                    for p in x.faults.values()
                ),
                sum(x.score for x in rows),
                sum(o.reached for x in rows for o in x.discovery.values())
                if self.trace
                else "-",
            )
        counts: dict[tuple[str, str], Counter[str]] = {}
        for row in data:
            for name, probe in row.faults.items():
                counts.setdefault((row.task, name), Counter())[outcome(probe)] += 1
        print("task fault caught unreached survived incidental")
        for (task, name), totals in sorted(counts.items()):
            print(
                task,
                name,
                totals["caught"],
                totals["unreached"],
                totals["survived"],
                totals["incidental"],
            )
        for focus, arm, metric in self.comparisons:
            scores = {
                k: v.score
                if metric == "score"
                else sum(o.reached for o in v.discovery.values())
                for k, v in indexed.items()
            }
            available = [
                (t, a)
                for t, a in blocks
                if (t, arm, a) in indexed and (t, focus, a) in indexed
            ]
            for label, subset in (
                ("matched", complete),
                ("available", available),
                ("assigned", blocks),
            ):
                pairs = [
                    (scores.get((t, arm, a), 0), scores.get((t, focus, a), 0))
                    for t, a in subset
                ]
                result = compare(pairs)
                print(
                    label,
                    metric,
                    focus,
                    "vs",
                    arm,
                    {k: result[k] for k in ("wins", "ties", "losses", "sign_test")},
                )

    def main(self) -> None:
        parser = argparse.ArgumentParser(description=self.description)
        parser.add_argument(
            "action", choices=("stage", "freeze", "replay", "controls", "summary")
        )
        parser.add_argument("path", type=Path, nargs="?")
        parser.add_argument("--output", type=Path)
        parser.add_argument(
            "--historical", action="store_true", help="use original author guidance"
        )
        parser.add_argument("--nonresponses", type=Path)
        opt = parser.parse_args()
        if opt.action == "controls":
            self.controls()
            return
        if opt.path is None:
            parser.error("expected a path")
        path = Path(opt.path).resolve()
        if opt.action == "stage":
            self.stage(path, historical=opt.historical)
        elif opt.action == "summary":
            self.summarize(path)
        elif opt.output is None:
            parser.error("missing --output")
        elif opt.action == "freeze":
            missing = (
                TypeAdapter(dict[str, str]).validate_json(
                    Path(opt.nonresponses).read_bytes()
                )
                if opt.nonresponses
                else {}
            )
            if not missing.keys() <= {"/".join(key) for key in self.assignments()}:
                parser.error("unrecognized assignment")
            archive = Path(opt.output)
            freeze(path, archive, self.assignments(), nonresponses=missing)
            (archive / "nonresponses.json").write_text(
                json.dumps(missing, indent=2) + "\n"
            )
        else:
            self.replay(path, Path(opt.output))

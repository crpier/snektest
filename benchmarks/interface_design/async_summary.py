"""Summarize frozen primary and exploratory results without pooling the two."""

lazy import statistics
lazy import sys
lazy from pathlib import Path

lazy from pydantic import BaseModel, Field, TypeAdapter

lazy from .async_study import ARMS, TASKS, Observation, assignments
lazy from .guides import compare
lazy from .prepare import MODELS


class Probe(BaseModel):
    witness: str | None
    observations: list[Observation]


class Submission(BaseModel):
    task: str
    arm: str
    model: str
    first_check: str
    ty: str
    valid: bool
    lines: int
    score: int
    faults: dict[str, Probe]
    discovery: dict[str, Observation] = Field(default_factory=dict)
    exploratory: dict[str, Probe]


def summarize(path: Path) -> None:
    data = TypeAdapter(list[Submission]).validate_json(path.read_bytes())
    indexed = {(x.task, x.arm, x.model): x for x in data}
    if set(indexed) != set(assignments()) or len(indexed) != len(data):
        raise ValueError(path)
    print("subset n first valid typed median_lines all_three primary grouped extra")
    for label in (*ARMS, *TASKS, *MODELS, "total"):
        rows = [x for x in data if label in (x.task, x.arm, x.model, "total")]
        print(
            label,
            len(rows),
            sum(x.first_check == "0 0" for x in rows),
            sum(x.valid for x in rows),
            sum(x.ty == "accepted" for x in rows),
            statistics.median(x.lines for x in rows),
            sum(x.valid and x.score == len(x.faults) for x in rows),
            sum(x.score for x in rows),
            sum(
                p.observations[-1].status == "group"
                for x in rows
                for p in x.faults.values()
                if p.witness is not None
            ),
            sum(p.witness is not None for x in rows for p in x.exploratory.values()),
        )
    for arm in ARMS:
        if arm == "example":
            continue
        paired = compare(
            [
                (indexed[t, "example", m].score, indexed[t, arm, m].score)
                for t in TASKS
                for m in MODELS
            ]
        )
        print(
            arm,
            "vs example:",
            {key: paired[key] for key in ("wins", "ties", "losses", "sign_test")},
        )


if __name__ == "__main__":
    summarize(Path(sys.argv[1]))

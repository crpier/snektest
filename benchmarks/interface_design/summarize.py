"""Summarize measured pilot outcomes; do not aggregate subjective grades."""

lazy import sys
lazy from pathlib import Path
lazy from statistics import median

lazy from pydantic import BaseModel, TypeAdapter

lazy from .prepare import FRAMEWORKS, MODELS, TASKS


class Result(BaseModel):
    task: str
    framework: str
    model: str
    first_check: str
    stable: bool
    typed: bool
    audit: bool
    sample: bool
    assigned_import: bool
    mutants: dict[str, str]
    registration: dict[str, str]
    lines: int

    @property
    def clean(self) -> bool:
        return self.typed and self.stable and self.assigned_import

    def rejected(self, probe: str) -> bool:
        return self.registration.get(probe, "invalid") not in {"accepted", "invalid"}


def summarize(label: str, rows: list[Result]) -> None:
    outcomes = [status for r in rows for status in r.mutants.values()]
    probes = [r for r in rows if r.registration.get("control") == "accepted"]
    print(
        f"| {label} | {len(rows)} | {sum(r.first_check == '0 0' for r in rows)}"
        f" | {sum(r.clean for r in rows)} | {sum(r.audit and r.sample for r in rows)}"
        f" | {outcomes.count('failure')}/{len(outcomes)} | {outcomes.count('error')}"
        f" | {sum(r.rejected('bytes') for r in probes)}/{len(probes)}"
        f" | {sum(r.rejected('missing') for r in probes)}/{len(probes)}"
        f" | {median(r.lines for r in rows)} |"
    )


def main() -> None:
    results = TypeAdapter(list[Result]).validate_json(Path(sys.argv[1]).read_bytes())
    print(
        "| Group | N | First | Clean | Audit + sample | Failure | Error | Bytes | Required | Median lines |"
    )
    print("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for framework in (*FRAMEWORKS, "hybrid"):
        group = [r for r in results if r.framework == framework]
        if group:
            summarize(framework, group)
    for model in MODELS:
        summarize(model, [r for r in results if r.model == model])
    for task in TASKS:
        summarize(task, [r for r in results if r.task == task])
    summarize("Overall", results)


if __name__ == "__main__":
    main()

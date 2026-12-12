"""Build single-fault subjects, independent behavioral controls and lifecycle probes."""

lazy import os
lazy import subprocess
lazy import sys
lazy from pathlib import Path
lazy from tempfile import TemporaryDirectory

lazy from pydantic import TypeAdapter

lazy from .prepare import SCENARIOS, TASKS

HIT = """
def _hit():
    with open("hits", "a", encoding="utf-8") as stream:
        print(1, file=stream)
"""

TRACE = """
def _record(*args):
    with open("events", "a", encoding="utf-8") as stream:
        print(*args, file=stream)
"""


def variants(
    task: str, faults: str = "mutations", *, activate: bool = True
) -> dict[str, str]:
    directory = SCENARIOS / task
    source = (directory / "subject.py.txt").read_text()
    mutations = TypeAdapter(dict[str, tuple[str, str]]).validate_json(
        (directory / f"{faults}.json").read_text()
    )
    result = {"reference": source}
    for name, (old, new) in mutations.items():
        if source.count(old) != 1:
            msg = f"{task}/{name}: ambiguous mutation"
            raise ValueError(msg)
        result[name] = source.replace(old, new)
        if faults in {"oracles", "recovery", "extra"}:
            result[name] += HIT
            if "_fault()" in new:
                # Record the same decision on a clean trace and a defective run.
                result[name] += f"\ndef _fault():\n    _hit()\n    return {activate}\n"
    return result


def audited(task: str) -> str:
    directory = SCENARIOS / task
    inserts = TypeAdapter(dict[str, str]).validate_json(
        (directory / "audit.json").read_text()
    )
    lines = (directory / "subject.py.txt").read_text().splitlines()
    for target, probe in inserts.items():
        if lines.count(target) != 1:
            raise ValueError(target)
        after = target.endswith("None:") or target.lstrip().startswith("raise ")
        lines.insert(lines.index(target) + int(after), probe)
    return "\n".join(lines) + "\n" + TRACE


def validate() -> None:
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        groups = [(task, "mutations", "witness") for task in TASKS]
        groups.append(("repo", "followup", "followup"))
        groups.append(("repo", "recovery", "recovery"))
        groups.extend(
            (task, "oracles", "witness" if task == "auth" else "oracles")
            for task in TASKS
        )
        for task, faults, control in groups:
            witness = (SCENARIOS / task / f"{control}.py.txt").read_text()
            for variant, source in variants(task, faults).items():
                (folder / "subject.py").write_text(source)
                result = subprocess.run(  # noqa: S603
                    [sys.executable, "-B", "-c", witness],
                    cwd=folder,
                    timeout=5,
                    text=True,
                    capture_output=True,
                    check=False,
                    env={**os.environ, "PYTHONPATH": ""},
                )
                if variant == "reference":
                    result.check_returncode()
                elif (
                    result.returncode != 1
                    or "AssertionError" not in result.stderr.splitlines()[-1]
                ):
                    msg = f"No behavioral witness: {task}/{variant}: {result.stderr}"
                    raise RuntimeError(msg)
            print(f"{task}/{faults}: reference accepted and all mutations detected")


if __name__ == "__main__":
    validate()

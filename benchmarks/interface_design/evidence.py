"""Measure whether a deliberately changed behavior produces a failing assertion."""

lazy import argparse
lazy import json
lazy from concurrent.futures import ThreadPoolExecutor
lazy from dataclasses import dataclass
lazy from pathlib import Path
lazy from tempfile import TemporaryDirectory

lazy from .evaluate import Outcome, audit, run
lazy from .prepare import ROOT, SCENARIOS, TEST, cases, prepare
lazy from .static_checks import diagnostic
lazy from .subjects import audited, validate, variants

DECISIONS = 36


@dataclass(frozen=True)
class Trial:
    folder: Path
    extras: Path
    framework: str
    original: str

    def isolate(
        self,
        source: str,
        selectors: list[str],
    ) -> str | None:
        """Require one witness independent of any previous test or leaked state."""
        for selector in selectors:
            # The clean and faulty processes must each select the same individual case.
            baseline = run(
                self.folder, self.extras, self.framework, self.original, selector
            )
            if baseline.status != "pass" or baseline.names != [selector]:
                continue
            hits = self.folder / "hits"
            hits.unlink(missing_ok=True)
            changed = run(self.folder, self.extras, self.framework, source, selector)
            if (
                hits.exists()
                and changed.status == "failure"
                and changed.assertions == (selector,)
            ):
                return selector
        return None

    def probe(
        self,
        source: str,
        clean: Outcome,
    ) -> dict[str, object]:
        hits = self.folder / "hits"
        hits.unlink(missing_ok=True)
        observed = run(self.folder, self.extras, self.framework, source)
        reached = hits.exists()
        signal = observed.status
        failed = sorted(set(observed.assertions).intersection(clean.names))
        if signal in ("pass", "failure", "error"):
            if not set(clean.names).issubset(observed.names):
                signal = "invalid"
            elif not reached:
                signal = "unreached" if signal == "pass" else "invalid"
            elif signal == "pass":
                signal = "survived"
            elif failed:
                signal = "assertion"
            else:
                signal = "incidental"
        witness = None
        if signal == "assertion":
            witness = self.isolate(source, failed)
            if witness is None:
                signal = "not_reproduced"
        return {
            "signal": signal,
            "reached": reached,
            "assertions": failed,
            "isolated": witness,
        }


def calibration(extras: Path) -> dict[str, int]:
    """Two green, identically exercised controls must receive opposite scores."""
    source = (SCENARIOS / "auth/control.py.txt").read_text()
    result = {}
    for kind, program in (
        ("meaningful", source),
        (
            "vacuous",
            source.replace("assert_eq(result, expected)", "assert_eq(result, result)"),
        ),
    ):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            prepare(folder, "auth", "hybrid", extras)
            if diagnostic(folder, extras, program) != "accepted":
                raise RuntimeError(kind)
            reference = run(folder, extras, "hybrid", audited("auth"))
            if not audit("auth", reference):
                raise RuntimeError(kind)
            changed = run(
                folder, extras, "hybrid", variants("auth", "oracles")["invert"]
            )
            if changed.names != reference.names or changed.status != (
                "failure" if kind == "meaningful" else "pass"
            ):
                raise RuntimeError(kind)
            result[kind] = len(changed.assertions)
    if result != {"meaningful": DECISIONS, "vacuous": 0}:
        raise RuntimeError(result)
    return result


def assess(key: tuple[str, str, str], extras: Path) -> dict[str, object]:
    task, framework, model = key
    group = "hybrid" if framework == "hybrid" else "pilot"
    path = ROOT / group / "attempts" / task / framework / f"{model}.py.txt"
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        prepare(folder, task, framework, extras)
        (folder / TEST).write_bytes(path.read_bytes())
        clean = run(folder, extras, framework, audited(task))
        checks = {}
        if audit(task, clean):
            faults = variants(task, "oracles")
            trial = Trial(folder, extras, framework, faults.pop("reference"))
            for name, source in faults.items():
                checks[name] = trial.probe(source, clean)
        return {
            "task": task,
            "framework": framework,
            "model": model,
            "reference": clean.status,
            "checks": checks,
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("extras", type=Path)
    parser.add_argument("output", type=Path)
    opt = parser.parse_args()
    extras = Path(opt.extras).resolve()
    validate()
    controls = calibration(extras)
    print("Assertions on inverted decisions:", controls)
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(
            pool.map(lambda key: assess(key, extras), cases() + cases(hybrid=True))
        )
    Path(opt.output).write_text(
        json.dumps({"controls": controls, "suites": results}, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()

"""Post hoc: remove observation scopes from copies, retaining the operations."""

lazy import ast
lazy import json
lazy import sys
lazy from concurrent.futures import ThreadPoolExecutor
lazy from pathlib import Path
lazy from tempfile import TemporaryDirectory
lazy from typing import override

lazy from .async_study import measure_suite
lazy from .async_summary import Submission
lazy from .contract_study import STUDY, setup
lazy from .panel import Results, outcome

HELPERS = ("assert_unchanged", "assert_conserved")


class RemoveScopes(ast.NodeTransformer):
    """Only direct unbound calls in with clauses, as used in this archive."""

    def __init__(self, names: tuple[str, ...]) -> None:
        self.names = names
        self.removed = 0

    def _keep(self, item: ast.withitem) -> bool:
        call = item.context_expr
        if not (
            isinstance(call, ast.Call)
            and isinstance(call.func, ast.Name)
            and call.func.id in self.names
        ):
            return True
        if item.optional_vars is not None:
            raise ValueError(ast.unparse(call))
        self.removed += 1
        return False

    def _scope(self, node: ast.With | ast.AsyncWith) -> ast.stmt | list[ast.stmt]:
        self.generic_visit(node)
        node.items = [item for item in node.items if self._keep(item)]
        return node if node.items else node.body

    @override
    def visit_With(self, node: ast.With) -> ast.stmt | list[ast.stmt]:
        return self._scope(node)

    @override
    def visit_AsyncWith(self, node: ast.AsyncWith) -> ast.stmt | list[ast.stmt]:
        return self._scope(node)


def analyze(session: Submission) -> dict[str, object]:
    task, arm, author = session.task, session.arm, session.model
    source = STUDY / "attempts" / task / arm / f"{author}.py.txt"
    program = source.read_text()
    report: dict[str, object] = {"task": task, "author": author}
    for label, names in (
        ("roundtrip", ()),
        ("without_unchanged", HELPERS[:1]),
        ("without_conserved", HELPERS[1:]),
        ("without_both", HELPERS),
    ):
        tree = ast.parse(program)
        remove = RemoveScopes(names)
        remove.visit(tree)
        copy = ast.unparse(tree)
        if any(isinstance(n, ast.Name) and n.id in names for n in ast.walk(tree)):
            raise ValueError(source, names)
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            setup(folder, task, arm)
            measured = measure_suite(
                folder, (task, arm, author), copy, session.first_check
            )
            trial = Submission.model_validate(measured)
        if not trial.valid or (not names and trial.faults != session.faults):
            raise RuntimeError(source, label)
        report[label] = {
            "removed": remove.removed,
            "ty": trial.ty,
            "score": trial.score,
            "outcomes": {name: outcome(p) for name, p in trial.faults.items()},
            "witnesses": {name: p.witness for name, p in trial.faults.items()},
        }
    return report


def main() -> None:
    primary = Results.model_validate_json((STUDY / "results.json").read_bytes())
    valid = [s for s in primary.sessions if s.valid and s.arm == "helpers"]
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(analyze, valid))
    Path(sys.argv[1]).write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()

"""Check registration, not test body errors, after changing an author's signature."""

lazy import ast
lazy import re
lazy import sys
lazy from pathlib import Path
lazy from tempfile import TemporaryDirectory

lazy from .prepare import ROOT, TEST, invoke, prepare


def diagnostic(folder: Path, extras: Path, source: str) -> str:
    (folder / TEST).write_text(source + "\n")
    ty = str(Path(sys.executable).with_name("ty"))
    code, out = invoke(
        folder,
        extras,
        [
            ty,
            "check",
            "--python",
            sys.executable,
            "--output-format",
            "concise",
            TEST,
        ],
    )
    if not code:
        return "accepted"
    match = re.search(r"error\[([\w-]+)\]", out)
    return str(match.group(1)) if match else "invalid"


def check_registration(
    source: str, task: str, framework: str, extras: Path, selectors: list[str]
) -> dict[str, str]:
    name = next(
        (sel.split("::")[-1].split("[")[0] for sel in selectors if "[" in sel), None
    )
    if name is None:
        return {}
    tree = ast.parse(source)
    for func in tree.body:
        if (
            isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef))
            and func.name == name
            and func.args.args
        ):
            break
    else:
        return {"control": "no candidate"}
    func.body = [ast.Pass()]
    last = func.args.args[-1]
    original = last.annotation
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        prepare(folder, task, framework, extras)

        control = diagnostic(folder, extras, ast.unparse(tree))
        if control != "accepted":
            return {"control": control}
        last.annotation = ast.Name(id="bytes", ctx=ast.Load())
        wrong = diagnostic(folder, extras, ast.unparse(tree))
        last.annotation = original
        func.args.kwonlyargs.append(
            ast.arg(arg="new_required", annotation=ast.Name(id="int", ctx=ast.Load()))
        )
        func.args.kw_defaults.append(None)
        return {
            "control": control,
            "function": func.name,
            "last": last.arg,
            "bytes": wrong,
            "missing": diagnostic(folder, extras, ast.unparse(tree)),
        }


def compare_probes(extras: Path) -> None:
    for path in sorted((ROOT / "probes").glob("*.txt")):
        source = path.read_text()
        changed = (
            source.replace("shared(ctx: Case)", "shared(ctx: Session)")
            if path.stem == "context"
            else source.replace("flag: bool", "flag: bytes")
        )
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            prepare(folder, "auth", path.stem, extras)
            control = diagnostic(folder, extras, source)
            result = diagnostic(folder, extras, changed)
            if control != "accepted" or changed == source or result == "invalid":
                raise RuntimeError(path)
            print(f"{path.stem}: control={control}, incompatible change={result}")


if __name__ == "__main__":
    compare_probes(Path(sys.argv[1]).resolve())

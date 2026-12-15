"""Private editor bridge: export locations from the public collection snapshot."""

from __future__ import annotations

lazy import ast
lazy import asyncio
lazy import json
lazy import os
lazy import sys
lazy import sysconfig
lazy import traceback
lazy from pathlib import Path


def locations(target: str, cursor: int) -> list[dict[str, str | int | None]]:
    # Match the cwd import path of `python -m snektest`, not the bridge directory.
    sys.path[0] = str(Path.cwd())
    from snektest import __version__, collect  # noqa: PLC0415 -- import after path setup

    if (
        sys.implementation.name != "cpython"
        or sys.version_info[:2] != (3, 15)
        or sysconfig.get_config_var("Py_GIL_DISABLED")
        or __version__ not in {"0.17.0", "0.17.1.dev0"}
    ):
        msg = "Expected GIL-enabled CPython 3.15 and Snektest 0.17.0 or 0.17.1.dev0"
        raise RuntimeError(msg)

    path = Path(target.partition("::")[0]).resolve(strict=True)
    source = path.read_bytes()
    snapshot = asyncio.run(collect(target))
    if path.read_bytes() != source:
        msg = "Test file changed during collection; retry"
        raise RuntimeError(msg)

    rows = [row for row in snapshot.tests if row.path == path]
    if cursor:
        # Registration is an exact line hint. Several rows may share it.
        registrations = [row for row in rows if row.registration_line == cursor]
        if registrations:
            rows = registrations
        else:
            # Starts alone cannot distinguish a test body from the helper below it.
            # Match the innermost lexical declaration, including undecorated scopes.
            enclosing: list[tuple[int, str]] = []
            for node in ast.walk(ast.parse(source, filename=str(path))):
                if isinstance(
                    node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
                ):
                    start = min(
                        (item.lineno for item in node.decorator_list),
                        default=node.lineno,
                    )
                    if start <= cursor <= (node.end_lineno or node.lineno):
                        enclosing.append((start, node.name))
            start, name = max(enclosing, default=(0, ""))
            rows = [
                row for row in rows if row.line == start and row.function_name == name
            ]

    return [
        {
            "selector": row.selector,
            "line": row.line,
            "registration_line": row.registration_line,
            "case_id": row.case_id,
        }
        for row in rows
    ]


def main() -> None:
    # Keep one JSON response even if project imports write directly to fd 1.
    # Normal capture still belongs to collect(); unstructured writes go to stderr.
    with os.fdopen(os.dup(1), "w", encoding="utf-8") as protocol:
        os.dup2(2, 1)
        try:
            rows = locations(sys.argv[1], int(sys.argv[2]))
            json.dump({"rows": rows}, protocol)
        except (
            Exception
        ) as error:  # Surface collector failures without parsing console output.
            diagnostic = "".join(traceback.format_exception(error))
            json.dump({"error": diagnostic[-8000:]}, protocol)


if __name__ == "__main__":
    main()

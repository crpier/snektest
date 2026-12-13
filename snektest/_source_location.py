"""Best-effort declaration navigation shared by both collection views."""

lazy from pathlib import Path
lazy from types import CodeType, FunctionType


def _declaration_code(function: object) -> CodeType | None:
    # Follow real Python wrappers only, without invoking callable attributes or
    # dictionary overrides on user-controlled wrapper metadata.
    seen: set[int] = set()
    while type(function) is FunctionType and id(function) not in seen:
        for key, wrapped in dict.items(vars(function)):
            if type(key) is str and key == "__wrapped__":
                seen.add(id(function))
                function = wrapped
                break
        else:
            return function.__code__
    return None


def resolve_source_path(
    filename: str, source_paths: dict[str, Path | None]
) -> Path | None:
    if filename not in source_paths:
        try:
            source_paths[filename] = Path(filename).resolve()
        except OSError, ValueError:
            source_paths[filename] = None
    return source_paths[filename]


def declaration_line(
    function: object, path: Path, source_paths: dict[str, Path | None]
) -> int | None:
    """Return a line only when the unwrapped code belongs to the collected file."""
    code = _declaration_code(function)
    if code is None or code.co_firstlineno < 1:
        return None
    filename = str.__str__(code.co_filename)
    if filename == str(path) or resolve_source_path(filename, source_paths) == path:
        return code.co_firstlineno
    return None

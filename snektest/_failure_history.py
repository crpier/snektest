"""Private, project-keyed CLI history of actionable selectors."""

from __future__ import annotations

lazy import json
lazy import ntpath
lazy import os
lazy import sys
lazy from contextlib import suppress
lazy from dataclasses import dataclass
lazy from hashlib import sha256
lazy from pathlib import Path
lazy from stat import S_ISREG
lazy from tempfile import NamedTemporaryFile
lazy from typing import cast

lazy from snektest.models import (
    CASE_ID_DELIMITERS,
    ArgsError,
    BadRequestError,
    FilterItem,
)

_MAX_BYTES = 1 << 20
_GUIDANCE = "Run Snektest without --failed or --no-cache to record new failure history."


def _cache_home() -> Path | None:
    xdg = Path(os.environ.get("XDG_CACHE_HOME", ""))
    if xdg.is_absolute():
        return xdg
    if os.name == "nt":
        local_appdata = Path(os.environ.get("LOCALAPPDATA", ""))
        return local_appdata if local_appdata.is_absolute() else None
    home = Path.home()
    if not home.is_absolute():
        return None
    return home / ("Library/Caches" if sys.platform == "darwin" else ".cache")


def _selector_parts(selector: str, *, stored: bool = False) -> tuple[Path, str]:
    path_text, separator, test = selector.partition("::")
    if stored and os.name == "posix" and path_text.startswith("file:"):
        path = Path.from_uri(path_text)
        if "::" not in str(path) or path.as_uri() != path_text:
            msg = "Invalid escaped history path"
            raise ValueError(msg)
    else:
        path = Path(path_text)
        if stored and (not path.is_absolute() or str(path) != path_text):
            msg = "Failure history selectors must use absolute test file paths"
            raise ValueError(msg)
    if (
        not separator
        or not path.name.startswith("test_")
        or path.suffix != ".py"
        or "\0" in path_text
        or (os.name == "nt" and ntpath.isreserved(str(path.relative_to(path.anchor))))
    ):
        msg = "Expected a test file and an exact test name"
        raise ValueError(msg)
    name, bracket, tail = test.partition("[")
    if not name.isidentifier() or (
        bracket
        and (
            not tail.endswith("]")
            or not tail[:-1]
            or any(delimiter in tail[:-1] for delimiter in CASE_ID_DELIMITERS)
        )
    ):
        msg = "Invalid exact test name or case ID"
        raise ValueError(msg)
    return path, test


def _unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        msg = "Duplicate history keys"
        raise ValueError(msg)
    return result


def _read_selectors(path: Path) -> list[object]:
    if not S_ISREG(path.lstat().st_mode):
        msg = "Failure history is not a regular file"
        raise ValueError(msg)
    with path.open("rb") as file:
        payload = file.read(_MAX_BYTES + 1)
    if len(payload) > _MAX_BYTES:
        msg = "Failure history exceeds its size limit"
        raise ValueError(msg)
    document: object = json.loads(
        payload.decode("utf-8"), object_pairs_hook=_unique_keys
    )
    if not isinstance(document, dict) or document.keys() != {"version", "selectors"}:
        msg = "Expected version and selectors"
        raise ValueError(msg)
    entries = cast("dict[str, object]", document)
    version, selectors = entries["version"], entries["selectors"]
    if type(version) is not int or version != 1 or not isinstance(selectors, list):
        msg = "Unsupported failure history format"
        raise ValueError(msg)
    return cast("list[object]", selectors)


def _filter_from_selector(selector: object, relative_to: Path | None) -> FilterItem:
    if not isinstance(selector, str):
        msg = "Failure history selectors must be strings"
        raise TypeError(msg)
    path, test = _selector_parts(selector, stored=True)
    if not path.is_file():
        msg = f"Stale --failed history: {str(path)[:200]!r} is not an existing test file. {_GUIDANCE}"
        raise BadRequestError(msg)
    if relative_to is not None:
        path = _relative_discovery_path(path, relative_to)
    if "::" in str(path):
        msg = "Cannot replay this selector from the current directory"
        raise ValueError(msg)
    return FilterItem(f"{path}::{test}", exact=True)


def _relative_discovery_path(path: Path, cwd: Path) -> Path:
    if "//" in (path.anchor, cwd.anchor):
        return path  # POSIX allows a distinct meaning for two leading slashes.
    # relpath normalizes '..', which can change the target after a symlink.
    # Rebase only the prefix before the first parent component.
    parts = path.parts
    stop = parts.index("..") if ".." in parts else len(parts)
    try:
        relative = os.path.relpath(Path(*parts[:stop]), cwd)
    except ValueError:  # Different Windows drive or UNC share.
        return path
    return Path(relative, *parts[stop:])


def _serialize(selectors: tuple[str, ...], cwd: Path) -> bytes:
    absolute_selectors = []
    remaining = _MAX_BYTES
    for selector in selectors:
        if len(selector) > remaining:
            msg = "Failure history exceeds its size limit"
            raise ValueError(msg)
        path, test = _selector_parts(selector)
        if not path.is_absolute():
            if path.anchor:
                msg = "Ambiguous drive-relative or rooted path"
                raise ValueError(msg)
            path = cwd / path
        # A POSIX cwd may contain '::' even when the discovery path does not.
        # Escape only those absolute paths; case IDs remain literal.
        stored_path = path.as_uri() if "::" in str(path) else str(path)
        absolute = f"{stored_path}::{test}"
        # Also bound the intermediate strings before JSON encoding.
        remaining -= len(absolute) + 3
        if remaining < 0:
            msg = "Failure history exceeds its size limit"
            raise ValueError(msg)
        absolute_selectors.append(absolute)
    payload = json.dumps(
        {"version": 1, "selectors": absolute_selectors}, separators=(",", ":")
    ).encode("ascii")
    if len(payload) > _MAX_BYTES:
        msg = "Failure history exceeds its size limit"
        raise ValueError(msg)
    return payload


@dataclass(frozen=True)
class History:
    """One invocation's best-effort cache location and initial working directory."""

    path: Path | None
    cwd: Path | None

    @classmethod
    def open(cls, project_root: Path) -> History:
        """Use the CLI-selected project root without reading or creating cache data."""
        try:
            cwd = Path.cwd()
            home = _cache_home()
            if home is not None:
                digest = sha256(os.fsencode(project_root.resolve())).hexdigest()
                return cls(home / "snektest" / "last-failed" / f"{digest}.json", cwd)
        except OSError, RuntimeError, ValueError:
            pass
        return cls(None, None)

    def load(self) -> list[FilterItem]:
        """Load exact filters in stored order, rejecting any unusable snapshot."""
        if self.path is None or self.cwd is None:
            msg = f"No user cache directory available for --failed. {_GUIDANCE}"
            raise BadRequestError(msg)

        try:
            selectors = _read_selectors(self.path)
            relative_to = self.cwd if Path.cwd() == self.cwd else None
            return [
                _filter_from_selector(selector, relative_to) for selector in selectors
            ]
        except FileNotFoundError as error:
            msg = f"No failure history found for --failed. {_GUIDANCE}"
            raise BadRequestError(msg) from error
        except (ArgsError, OSError, RecursionError, TypeError, ValueError) as error:
            msg = f"Invalid or unreadable failure history for --failed. {_GUIDANCE}"
            raise BadRequestError(msg) from error

    def save(self, selectors: tuple[str, ...]) -> bool:
        """Replace history atomically; unrepresentable payloads invalidate old data."""
        if self.path is None or self.cwd is None:
            return False
        try:
            payload = _serialize(selectors, self.cwd)
        except ValueError:
            # Never keep replaying earlier failures if the new payload is invalid
            # or oversized; an absent file is not an intentional empty snapshot.
            with suppress(OSError, ValueError):
                self.path.unlink(missing_ok=True)
            return False

        try:
            _replace(self.path, payload)
        except OSError, ValueError:
            return False
        return True


def _replace(path: Path, payload: bytes) -> None:
    path.parent.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.parent.mkdir(mode=0o700, exist_ok=True)
    temporary: Path | None = None
    try:
        with NamedTemporaryFile("wb", dir=path.parent, delete=False) as file:
            temporary = Path(file.name)
            _ = file.write(payload)
        temporary.replace(path)
    except BaseException:
        if temporary is not None:
            with suppress(OSError):
                temporary.unlink(missing_ok=True)
        raise

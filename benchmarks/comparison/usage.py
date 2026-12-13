"""Collect numeric Pi usage from explicitly mapped, finished author sessions."""

lazy import argparse
lazy import json
lazy import re
lazy from collections import Counter
lazy from dataclasses import dataclass, field
lazy from datetime import datetime
lazy from pathlib import Path
lazy from typing import Any

lazy from benchmarks.comparison.guidance_manifest import fingerprint, validate_guidance
lazy from benchmarks.comparison.report_data import (
    GUIDANCE_REQUESTS,
    USAGE_KEYS,
    nonnegative,
    read_jobs,
)

TOKEN_FIELDS = tuple(field for field in USAGE_KEYS.values() if field != "cost.total")
FIELDS = (*TOKEN_FIELDS, "cost.total", "cost.totalFromProvider")


def timestamp(value: object) -> datetime | None:
    if isinstance(value, str):
        try:
            time = datetime.fromisoformat(value)
        except ValueError:
            return None
        if time.tzinfo is not None:
            return time
    return None


def usage_values(message: dict[str, Any]) -> dict[str, int | float]:
    usage = message.get("usage")
    if not isinstance(usage, dict):
        return {}
    result = {
        key: value
        for key in TOKEN_FIELDS
        if (value := nonnegative(usage.get(key), count=True)) is not None
    }
    cost = usage.get("cost")
    if isinstance(cost, dict):
        if (total := nonnegative(cost.get("total"), count=False)) is not None:
            result["cost.total"] = total
        flag = cost.get("totalFromProvider")
        if isinstance(flag, bool):
            result["cost.totalFromProvider"] = int(flag)
    return result


def message_record(
    line: bytes, flags: set[str]
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    if not line.strip():
        return None
    try:
        entry = json.loads(line)
    except ValueError, RecursionError:
        flags.add("unreadable_record")
        return None
    if not isinstance(entry, dict):
        flags.add("unreadable_record")
        return None
    if entry.get("type") != "message":
        return None
    message = entry.get("message")
    if not isinstance(message, dict):
        flags.add("invalid_message")
        return None
    return entry, message


class SessionStats:
    def __init__(self) -> None:
        self.totals: dict[str, int | float] = {}
        self.missing: Counter[str] = Counter()
        self.flags: set[str] = set()
        self.models: set[str] = set()
        self.calls: Counter[str] = Counter(
            dict.fromkeys(
                (
                    "assistant_calls",
                    "tool_calls",
                    "provider_errors",
                    "aborted_calls",
                    "duplicate_assistant_entries",
                ),
                0,
            )
        )

    def observe(self, message: dict[str, Any]) -> bool:
        self.calls["assistant_calls"] += 1
        model = identifier(message.get("model"))
        if re.fullmatch(r"[a-zA-Z0-9._-]{1,100}", model):
            self.models.add(model)
        stop = identifier(message.get("stopReason"))
        self.calls["aborted_calls"] += stop == "aborted"
        self.calls["provider_errors"] += stop != "aborted" and (
            stop == "error" or bool(message.get("errorMessage"))
        )
        content = message.get("content")
        if not isinstance(content, list):
            self.flags.add("missing_assistant_content")
            content = []
        tools = sum(
            isinstance(block, dict) and block.get("type") == "toolCall"
            for block in content
        )
        self.calls["tool_calls"] += tools
        values = usage_values(message)
        for key in FIELDS:
            if key in values:
                self.totals[key] = self.totals.get(key, 0) + values[key]
            else:
                self.missing[key] += 1
        return stop == "stop" and not tools

    def summarize(self, elapsed: float | None, *, terminal: bool) -> dict[str, Any]:
        if not terminal:
            self.flags.add("no_clean_terminal_reply")
        if elapsed is None:
            self.flags.add("elapsed_unavailable")
        if self.missing:
            self.flags.add("missing_usage")
        if not self.calls["assistant_calls"]:
            self.flags.add("no_assistant_messages")
        return {
            "matched_sessions": 1,
            "incomplete": bool(self.flags),
            "flags": sorted(self.flags),
            "models": sorted(self.models),
            **self.calls,
            "elapsed_seconds": elapsed,
            "usage": {field: self.totals.get(field) for field in FIELDS},
            "missing_usage": dict(self.missing),
        }


@dataclass
class GuidanceRequests:
    work: Path
    files: set[str]
    sha256: str
    local_cwd: bool = False
    counts: Counter[str] = field(default_factory=Counter)

    def classify_read(self, raw: str) -> str | None:
        path = Path(raw)
        if path.is_absolute():
            if not path.is_relative_to(self.work):
                return None
            path = path.relative_to(self.work)
        name = path.as_posix()
        if name not in self.files:
            return None
        if name.startswith(".agents/skills/") and path.name == "SKILL.md":
            return "skill_read"
        if name.startswith("docs/examples/"):
            return "examples_read"
        if name == "GUIDE.md" or name.startswith("docs/") or "/references/" in name:
            return "docs_read"
        return None

    def classify(self, block: dict[str, Any]) -> str | None:
        args = block.get("arguments")
        if not isinstance(args, dict):
            return None
        if block.get("name") == "read" and isinstance(raw := args.get("path"), str):
            return self.classify_read(raw)
        if (
            self.local_cwd
            and "snektest" in self.files
            and block.get("name") == "bash"
            and isinstance(cmd := args.get("command"), str)
            and (
                match := re.fullmatch(
                    r"\./snektest[ \t]+(--agent-docs(?:[ \t]+[\w-]+)?|--examples|--example[ \t]+[\w-]+)",
                    cmd.strip(),
                )
            )
        ):
            return "docs_cli" if match[1].startswith("--agent-docs") else "examples_cli"
        return None

    def observe(self, message: dict[str, Any]) -> None:
        content = message.get("content")
        if isinstance(content, list):
            for block in content:
                if (
                    isinstance(block, dict)
                    and block.get("type") == "toolCall"
                    and (label := self.classify(block)) is not None
                ):
                    self.counts[label] += 1


def collect(path: Path, guidance: GuidanceRequests | None = None) -> dict[str, Any]:
    stats = SessionStats()
    seen: set[tuple[str, ...]] = set()
    start = end = None
    has_user = terminal = False
    with path.open("rb") as stream:
        for index, line in enumerate(stream):
            if index == 0 and guidance is not None:
                try:
                    header = json.loads(line)
                except ValueError:
                    header = None
                guidance.local_cwd = (
                    isinstance(header, dict)
                    and header.get("type") == "session"
                    and header.get("cwd") == str(guidance.work)
                )
            if (parsed := message_record(line, stats.flags)) is None:
                continue
            entry, message = parsed
            role = message.get("role")
            if role == "user" and not has_user:
                has_user = True
                start = timestamp(entry.get("timestamp"))
            if role != "assistant":
                terminal = False
            elif duplicate(entry, message, seen):
                stats.calls["duplicate_assistant_entries"] += 1
            else:
                terminal = stats.observe(message)
                if guidance is not None and guidance.local_cwd:
                    guidance.observe(message)
                end = timestamp(entry.get("timestamp"))
    elapsed = (
        (end - start).total_seconds()
        if start is not None and end is not None and end >= start
        else None
    )
    result = stats.summarize(elapsed, terminal=terminal and has_user)
    if (
        guidance is not None
        and guidance.local_cwd
        and set(result["flags"]) <= {"missing_usage", "elapsed_unavailable"}
    ):
        result["guidance_requests"] = {
            "sha256": guidance.sha256,
            "counts": {name: guidance.counts[name] for name in GUIDANCE_REQUESTS},
        }
    return result


def identifier(value: object) -> str:
    return value if isinstance(value, str) else ""


def duplicate(
    entry: dict[str, Any], message: dict[str, Any], seen: set[tuple[str, ...]]
) -> bool:
    keys = set()
    if entry_id := identifier(entry.get("id")):
        keys.add(("entry", entry_id))
    if response := identifier(message.get("responseId")):
        keys.add(
            (
                "response",
                identifier(message.get("provider")),
                identifier(message.get("model")),
                response,
            )
        )
    repeated = bool(seen & keys)
    seen.update(keys)
    return repeated


def session_paths(mappings: list[str], job_ids: set[str]) -> dict[str, Path]:
    result: dict[str, Path] = {}
    identities: set[tuple[int, int]] = set()
    for mapping in mappings:
        job, _, filename = mapping.partition("=")
        if job not in job_ids or job in result or not filename:
            msg = (
                "each --session must map a distinct job from jobs.json to a JSONL file"
            )
            raise ValueError(msg)
        path = Path(filename).resolve(strict=True)
        if path.suffix != ".jsonl" or not path.is_file():
            msg = "each --session must name a regular .jsonl file"
            raise ValueError(msg)
        stat = path.stat()
        identity = (stat.st_dev, stat.st_ino)
        if identity in identities:
            msg = "a session file cannot be mapped to multiple jobs"
            raise ValueError(msg)
        identities.add(identity)
        result[job] = path
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "run", type=Path, help="external run directory containing jobs.json"
    )
    parser.add_argument(
        "--session",
        action="append",
        required=True,
        metavar="JOB=FILE",
        help="explicit mapping; repeat for each consenting, finished author session",
    )
    args = parser.parse_args()
    out = args.run / "usage.json"
    if out.exists():
        parser.error("usage.json already exists; move it before collecting again")
    try:
        run = args.run.resolve()
        paths = session_paths(args.session, {job.id for job in read_jobs(run)})
        guidance = validate_guidance(run)
        usage = {
            job: collect(
                path,
                GuidanceRequests(
                    run / "work" / job,
                    set(guidance["jobs"][job]["files"]),
                    fingerprint(guidance),
                )
                if guidance is not None
                else None,
            )
            for job, path in paths.items()
        }
        payload = json.dumps(usage, indent=2, allow_nan=False) + "\n"
        with out.open("x", encoding="utf-8") as handle:
            handle.write(payload)
    except OSError:
        parser.error("cannot read the explicit inputs or create a fresh usage.json")
    except ValueError, RecursionError:
        parser.error("invalid manifest, session mapping or numeric usage")
    print(
        f"Wrote usage.json for {len(usage)} mapped author sessions (including incomplete sessions)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Claude Code transcripts -> number-only task records. Prompt text is read to classify a record, then dropped."""
import json
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


@dataclass(frozen=True)
class Turn:
    project: int                # project index, never the folder name
    start: float                # epoch seconds of the human prompt
    dur: float                  # seconds
    tool_ts: tuple[float, ...]  # seconds from start, one per tool call, sorted
    gap: float                  # longest interval between consecutive times, start included
    asked: bool                 # an AskUserQuestion tool call happened


def default_root() -> Path:
    base = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(base) if base else Path.home() / ".claude") / "projects"


def _ts(s) -> float:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def _prompt(d: dict, content) -> str | None:
    """Human prompt text, or None if this user record is a tool result / meta / injected tag."""
    if d.get("type") != "user" or d.get("isMeta") or d.get("isSidechain") or d.get("isCompactSummary"):
        return None
    if isinstance(content, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
            return None
        content = " ".join(b.get("text", "") for b in content
                           if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str))
    if not isinstance(content, str) or not content.strip():
        return None
    if content.startswith(("<local-command", "<system-reminder", "<task-notification")):
        return None
    return content


def _file_turns(path: Path, project: int) -> list[Turn]:
    tasks, cur = [], None
    try:
        with path.open(errors="replace") as f:
            for line in f:
                try:
                    d = json.loads(line)
                    t = _ts(d["timestamp"])  # no timestamp, or an unparseable one: skip the record
                    msg = d.get("message")
                    content = msg.get("content") if isinstance(msg, dict) else None
                    p = _prompt(d, content)
                except (ValueError, TypeError, KeyError, AttributeError):
                    continue
                if p is not None and "[Request interrupted by user" not in p:
                    if cur:
                        tasks.append(cur)
                    cur = {"start": t, "events": [], "tools": [], "ms": 0, "interrupted": False, "asked": False}
                    continue
                if cur is None:
                    continue
                if p is not None:
                    cur["interrupted"] = True
                if d.get("type") == "system" and d.get("subtype") == "turn_duration":
                    ms = d.get("durationMs")
                    cur["ms"] += ms if isinstance(ms, (int, float)) else 0
                if d.get("type") in ("user", "assistant") and not d.get("isSidechain"):
                    cur["events"].append(t)
                    if d["type"] == "assistant" and isinstance(content, list):
                        for b in content:
                            if isinstance(b, dict) and b.get("type") == "tool_use":
                                cur["tools"].append(t)
                                cur["asked"] |= b.get("name") == "AskUserQuestion"
    except OSError:
        pass
    if cur:
        tasks.append(cur)
    out = []
    for c in tasks:
        if not c["events"] or c["interrupted"]:
            continue
        ev = sorted([c["start"]] + c["events"])
        dur = c["ms"] / 1000 if c["ms"] else ev[-1] - c["start"]
        if dur > 1:
            out.append(Turn(project, c["start"], dur, tuple(x - c["start"] for x in sorted(c["tools"])),
                            max(b - a for a, b in zip(ev, ev[1:])), c["asked"]))
    return out


def load_turns(root: Path) -> list[Turn]:
    files = sorted(Path(root).glob("*/*.jsonl"))  # top level only; subagent transcripts live one level deeper
    folders = sorted({f.parent.name for f in files})
    turns = [t for f in files for t in _file_turns(f, folders.index(f.parent.name))]
    return sorted(turns, key=lambda t: t.start)

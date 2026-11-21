"""Record builders shaped like real Claude Code transcript lines. No tests here."""
import json
from datetime import datetime, timedelta, timezone

T0 = datetime(2026, 11, 1, 10, 0, tzinfo=timezone.utc)


def at(s):
    return (T0 + timedelta(seconds=s)).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def prompt(s, text):
    return {"type": "user", "timestamp": at(s), "message": {"role": "user", "content": text}}


def tool(s, name="Bash"):
    return {"type": "assistant", "timestamp": at(s),
            "message": {"content": [{"type": "tool_use", "name": name, "input": {}}]}}


def result(s):
    return {"type": "user", "timestamp": at(s),
            "message": {"content": [{"type": "tool_result", "tool_use_id": "x", "content": "ok"}]}}


def reply(s):
    return {"type": "assistant", "timestamp": at(s), "message": {"content": [{"type": "text", "text": "done"}]}}


def duration(s, ms):
    return {"type": "system", "subtype": "turn_duration", "durationMs": ms, "timestamp": at(s), "isMeta": False}


def compact(s):
    return {"type": "user", "isCompactSummary": True, "timestamp": at(s),
            "message": {"content": "This session is being continued from a previous conversation."}}


def write(path, items):
    """One JSON line per dict, raw strings as-is; the last line gets no newline."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(i if isinstance(i, str) else json.dumps(i) for i in items))


def write_fixture(root):
    write(root / "-home-alice-proj-a" / "s1.jsonl", [
        prompt(0, "SECRET-PROMPT-7f3a fix the build"), tool(2), result(5), {**tool(6), "isSidechain": True},
        reply(8), duration(9, 9000),
        {"type": "assistant", "timestamp": at(9.5), "message": None},
        {"type": "user", "timestamp": at(9.6), "message": {"content": {"weird": 1}}},
        prompt(100, "second task"), tool(102), compact(110), tool(115), reply(120), duration(121, 20000),
        {"type": "user", "timestamp": at(130), "message": {"content": "<task-notification>done</task-notification>"}},
        reply(135), duration(136, 6000),
        prompt(200, "third task"), tool(201, "AskUserQuestion"), result(260), reply(262),
        prompt(300, "fourth task"),
        {"type": "user", "timestamp": at(305),
         "message": {"content": [{"type": "text", "text": "[Request interrupted by user]"}]}},
        prompt(400, "fifth task"), reply(400.5),
        "{not json",
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash"}]}},
        '{"type":"user","timestamp":"2026-11-01T1',
    ])
    write(root / "-home-alice-proj-b" / "s2.jsonl", [
        {"type": "user", "isMeta": True, "timestamp": at(999), "message": {"content": "meta"}},
        prompt(1000, "<command-name>/review</command-name>"),
        {"type": "user", "timestamp": at(1001), "message": {"content": "<local-command-stdout>ok</local-command-stdout>"}},
        {"type": "user", "timestamp": at(1003), "message": {"content": "<system-reminder>x</system-reminder>"}},
        tool(1004), result(1010), reply(1030),
    ])
    write(root / "-home-alice-proj-b" / "s2" / "subagents" / "agent-1.jsonl",
          [prompt(2000, "subagent prompt"), reply(2005)])

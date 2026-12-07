"""Deadline Greg: one hook script for every event. `greg_hook.py <Event>`, hook JSON on stdin.

Stdlib only. No network except `/greg feedback`, which posts the text, stats and (opt-in) log it prints.
Fails open: any error -> exit 0, nothing on stdout, one line in <data>/errors.
Nothing written anywhere holds prompt text, paths or project names.
"""
from __future__ import annotations  # `int | None` hints load on Python 3.9, macOS's /usr/bin/python3

import hashlib
import hmac
import json
import os
import platform
import re
import secrets
import statistics
import sys
import time
import urllib.request
import webbrowser
from datetime import datetime
from pathlib import Path
from urllib.parse import quote_plus, urlencode

MODES = ("off", "prompt", "countdown", "stop")
WAKEUPS = ("<task-notification", "<agent-message", "<cross-session-message")  # spike 2026-11-25
CMD = re.compile(r"^[/$](?:deadline-greg:)?greg(?:\s+(.*))?$", re.S)  # `$` is how Codex names a skill
ALLOW_LATE = ("SubagentHandback", "TaskStop")  # denying the hand-back drops the subagent's report
GRACE_S = 60  # the report gets a minute; past it the backstop ends the turn
ISSUES = "https://github.com/stavrosmachinima/deadline-greg/issues/new"
# The maintainer's Google Form; answers land in a Sheet. Same form and fields as greg-eta's /eta feedback.
FORM = "https://docs.google.com/forms/d/e/1FAIpQLSehoPc_dO_HPNWwjJiLzisPVlqYWKxJY6OyIbNYntu8_AQrGw/formResponse"
FORM_FIELDS = ("entry.632699528", "entry.1294666554", "entry.574526149")  # message, meta, history
HISTORY_MAX = 28_000  # encoded bytes; Google answers 413 to a post over ~32 KB (measured 2026-11-27)
USAGE = "3pm sharp. You hear me? Usage: /greg 10m <task>  (time: 90s, 10m, 1h). Tell Greg off: /greg feedback <text>."


def parse_time(s: str) -> int | None:
    m = re.fullmatch(r"(\d+)([smh])", s or "")
    if not m:
        return None
    secs = int(m[1]) * {"s": 1, "m": 60, "h": 3600}[m[2]]
    return secs if 10 <= secs <= 8 * 3600 else None


# ponytail: digits only, "ten minutes" / "half an hour" don't trigger. Bare "in 10 minutes" is left out on purpose:
# "remind me in 10 minutes" / "the build finishes in 10 minutes" aren't deadlines.
_AMOUNT = r"(\d+)\s*-?\s*(s|secs?|seconds?|m|mins?|minutes?|h|hrs?|hours?)\b"
NL_BEFORE = re.compile(r"\b(?:you(?:'ve|\s+have)?\s+got|you(?:\s+only)?\s+have|within|in\s+under|in\s+less\s+than"
                       r"|deadline(?:\s+of|\s+is|:)?|time\s*limit(?:\s+of|\s+is|:)?)\s+" + _AMOUNT, re.I)
NL_AFTER = re.compile(r"\b" + _AMOUNT + r"\s+(?:deadline|time\s*limit)\b", re.I)
# ponytail: STE100 wording (one action per sentence, report parts as a numbered list) so the agent can't misread it.
NL_RULES = (" Before you start, write one line: `Greg estimate: N tool calls`. At the end, write a short report"
            " with three parts:\n1. Done.\n2. Not done.\n3. What is left and how to finish it.")


def nl_deadline(prompt: str) -> int | None:
    """Seconds from a plain-English deadline: 'you have 10 minutes', 'within 1h', '15-minute deadline'."""
    m = NL_BEFORE.search(prompt) or NL_AFTER.search(prompt)
    return parse_time(m[1] + m[2][0].lower()) if m else None


# --- files --------------------------------------------------------------------------------------------------


def _state_path(data: Path, session: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", session or "none")
    return data / "sessions" / f"{safe}.json"


def load_state(data: Path, session: str) -> dict:
    try:
        st = json.loads(_state_path(data, session).read_text())
        return st if isinstance(st, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(data: Path, session: str, state: dict) -> None:
    p = _state_path(data, session)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(state))
    os.replace(tmp, p)


def append_log(path: Path, line: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as f:  # one short write per line: O_APPEND keeps parallel sessions' lines whole
        f.write(json.dumps(line) + "\n")


def log_path(data: Path, env: dict) -> Path:
    return Path(env["GREG_LOG"]) if env.get("GREG_LOG") else data / "log.jsonl"


def project_id(data: Path, cwd: str) -> str:
    kp = data / "key"
    try:
        key = kp.read_bytes()
    except OSError:
        data.mkdir(parents=True, exist_ok=True)
        key = secrets.token_bytes(32)
        try:
            with open(kp, "xb") as f:
                f.write(key)
        except FileExistsError:  # another session made it first
            key = kp.read_bytes()
    return hmac.new(key, (cwd or "").encode(), hashlib.sha256).hexdigest()[:8]


# --- task lifecycle -----------------------------------------------------------------------------------------


def _mode(env: dict) -> str:
    m = env.get("GREG_MODE", "stop")
    return m if m in MODES else "stop"


def _clock(t: float) -> str:
    return time.strftime("%H:%M:%S", time.localtime(t))


def _span(secs: float) -> str:
    secs = int(secs)
    return f"{secs // 60} min" if secs % 60 == 0 else f"{secs} s"


ESTIMATE = re.compile(r"Greg estimate:\s*(\d+)")


def _ts(s) -> float | None:
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except (AttributeError, TypeError, ValueError):
        return None


def _blocks(d: dict) -> list:
    """One transcript line as Claude-style content blocks: Claude Code's main-chain records or a Codex rollout."""
    if d.get("type") == "assistant" and not d.get("isSidechain"):
        return d["message"].get("content") or []
    p = d.get("payload") if d.get("type") == "response_item" else None
    if not p:
        return []
    if p.get("type", "").endswith("_call"):  # function_call, custom_tool_call, local_shell_call, web_search_call
        return [{"type": "tool_use"}]
    if p.get("type") == "message" and p.get("role") == "assistant":
        return [{"type": "text", "text": c.get("text")} for c in p.get("content") or []]
    return []


def scan_transcript(path: Path, start: float, deadline: float) -> dict:
    """Assistant records since `start`: tool calls, calls after the deadline, the estimate, the model."""
    out = {"tool_calls": None, "after_deadline_calls": None, "estimate_calls": None, "model": None}
    try:
        f = open(path, errors="replace")
    except (OSError, TypeError):
        return out
    calls = late = 0
    with f:
        for line in f:
            try:
                d = json.loads(line)
                if d.get("type") == "turn_context":  # Codex writes the model once per turn
                    out["model"] = d["payload"].get("model") or out["model"]
                    continue
                t = _ts(d.get("timestamp"))
                if t is None or t < start:
                    continue
                for b in _blocks(d):
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_use":
                        calls += 1
                        late += t > deadline
                    elif b.get("type") == "text" and out["estimate_calls"] is None:
                        m = ESTIMATE.search(b.get("text") or "")
                        if m:
                            out["estimate_calls"] = int(m[1])
                if d.get("type") == "assistant" and not d.get("isSidechain"):
                    out["model"] = d["message"].get("model") or out["model"]
            except (ValueError, AttributeError, KeyError, TypeError):
                continue
    out.update(tool_calls=calls, after_deadline_calls=late)
    return out


def close_task(data: Path, env: dict, state: dict, payload: dict, now: float, end: str) -> dict | None:
    """Append the task's log line once, mark it logged, return the line. `end`: done | interrupted | error | cut."""
    task = state.get("task")
    if not task or task.get("logged"):
        return None
    finish = now if end in ("done", "cut", "error") else (task.get("last_stop") or now)
    overrun = max(0.0, finish - task["deadline"])
    scan = scan_transcript(payload.get("transcript_path"), task["start"], task["deadline"])
    line = {
        "v": 1, "session": payload.get("session_id"), "task": task["id"], "ts": round(now),
        "project": project_id(data, payload.get("cwd", "")), "mode": task["mode"],
        "deadline_s": round(task["deadline"] - task["start"]), "elapsed_s": round(finish - task["start"]),
        "on_time": overrun <= GRACE_S and not scan["after_deadline_calls"], "overrun_s": round(overrun),
        **scan, "end": end, "agent": env.get("GREG_AGENT") or "claude-code",
    }
    append_log(log_path(data, env), line)
    task["logged"] = True
    return line


def _stop_line(line: dict) -> str:
    e = line["elapsed_s"]
    took = f"{e // 60}m {e % 60}s" if e >= 60 else f"{e}s"
    verdict = "on time" if line["on_time"] else f"late ({line['overrun_s']} s over)"
    if line["after_deadline_calls"]:
        verdict += f", {line['after_deadline_calls']} tool calls after the deadline"
    return f"Greg: {took}, {verdict}. Was it done? /greg yes | partly | no"


VERDICTS = ("yes", "partly", "no")


def _block(reason: str) -> dict:
    """Handled by the hook: no model turn. suppressOriginalPrompt is meant to hide the prompt line; Claude Code 2.1.337 still shows it."""
    return {"decision": "block", "reason": reason, "suppressOriginalPrompt": True}


def read_log(path: Path) -> list[dict]:
    """Task lines, each with `verdict` merged in (last verdict line per task wins, default "unknown")."""
    tasks, verdicts = {}, {}
    try:
        lines = Path(path).read_text(errors="replace").splitlines()
    except OSError:
        return []
    for raw in lines:
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(d, dict) or "task" not in d:
            continue
        if "verdict" in d:
            verdicts[d["task"]] = d["verdict"]
        elif "end" in d:
            tasks[d["task"]] = d
    return [{**t, "verdict": verdicts.get(k, "unknown")} for k, t in tasks.items()]


def stats_text(tasks: list[dict]) -> str:
    if not tasks:
        return "No /greg tasks yet. Greg is waiting: /greg 10m <task>"
    n = len(tasks)
    on_time = sum(1 for t in tasks if t.get("on_time"))
    v = {k: sum(1 for t in tasks if t.get("verdict") == k) for k in (*VERDICTS, "unknown")}
    out = [f"Greg's books: {n} task{'s' * (n != 1)}, on time {round(100 * on_time / n)}%.",
           f"Done: yes {v['yes']}, partly {v['partly']}, no {v['no']}, not judged {v['unknown']}."]
    late = [t["overrun_s"] for t in tasks if not t.get("on_time") and t.get("overrun_s")]
    if late:
        out.append(f"Late ones ran over by {round(statistics.median(late))} s (median).")
    ratios = [t["tool_calls"] / t["estimate_calls"] for t in tasks if t.get("estimate_calls") and t.get("tool_calls")]
    if ratios:
        out.append(f"Tool calls vs the agent's estimate: {statistics.median(ratios):.1f}x (median of {len(ratios)}).")
    return " ".join(out)


def feedback_meta(plugin: str, stats: str, agent: str) -> str:
    try:
        version = json.loads((Path(__file__).resolve().parents[1] / ".claude-plugin/plugin.json").read_text())["version"]
    except (OSError, ValueError, KeyError):
        version = "?"
    return f"{plugin} {version} · {agent or 'claude-code'} · {platform.system()} {platform.machine()}\n\n{stats}"


def feedback_url(plugin: str, text: str, meta: str) -> str:
    """A pre-filled new-issue link: the fallback when the form post fails."""
    body = f"{text or 'What happened, and what did you expect?'}\n\n---\n{meta}"
    return f"{ISSUES}?{urlencode({'title': f'[{plugin}] ' + (text[:60] or 'feedback'), 'labels': 'feedback', 'body': body})}"


def send_feedback(message: str, meta: str, history: str) -> bool:
    """POST to the feedback form. True only when Google recorded it (a sign-in-only form answers 401)."""
    req = urllib.request.Request(FORM, urlencode(dict(zip(FORM_FIELDS, (message, meta, history)))).encode())
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return r.status == 200 and r.url == FORM  # a closed form redirects to /closedform, which answers 200
    except OSError:  # URLError, HTTPError, timeout
        return False


def newest_lines(lines: list[str], cap: int = HISTORY_MAX) -> list[str]:
    """The newest whole lines whose form-encoded size fits in `cap` bytes, oldest first."""
    out, size = [], 0
    for line in reversed(lines):
        size += len(quote_plus(line)) + 3  # + the encoded newline
        if size > cap:
            break
        out.append(line)
    return out[::-1]


def _feedback(data: Path, env: dict, tail: str) -> dict:
    parts = tail.split(None, 1)
    with_history = parts[:1] == ["--history"]
    text = (parts[1] if len(parts) > 1 else "") if with_history else tail
    if not text and not with_history:
        return _block("Tell Greg what: /greg feedback <text>. Add --history to send your task log too.")
    path = log_path(data, env)
    meta = feedback_meta("deadline-greg", stats_text(read_log(path)), env.get("GREG_AGENT", ""))
    try:
        lines = newest_lines(path.read_text(errors="replace").splitlines()) if with_history else []
    except OSError:
        lines = []
    if send_feedback(text, meta, "\n".join(lines)):
        sent = f" and {len(lines)} log lines (no prompts or paths)" if with_history else ""
        return _block(f"Greg got it, thanks. Sent your text, this{sent}:\n{meta}")
    url = feedback_url("deadline-greg", text, meta)
    # ponytail: auto-open only where a desktop is likely; over SSH the printed link is the way
    if sys.platform in ("darwin", "win32") or env.get("DISPLAY") or env.get("WAYLAND_DISPLAY"):
        try:
            webbrowser.open(url)
        except Exception:
            pass
    return _block(f"Greg couldn't send it. Pre-filled on GitHub instead; check it and submit:\n{url}")


def _user_prompt(payload: dict, now: float, data: Path, env: dict) -> dict | None:
    session = payload.get("session_id", "")
    prompt = (payload.get("prompt") or "").strip()
    if prompt.startswith(WAKEUPS):
        return None
    state = load_state(data, session)
    m = CMD.match(prompt)
    secs = None if m else nl_deadline(prompt)
    if not m and not secs:  # an ordinary prompt ends any running task (the Esc case) and starts no deadline
        if state.get("task"):
            close_task(data, env, state, payload, now, "interrupted")
            state["task"] = None
            save_state(data, session, state)
        return None
    if not m:
        return _start(data, env, state, payload, session, now, secs, NL_RULES)

    raw = (m[1] or "").strip()
    first, tail = (raw.split(None, 1) + ["", ""])[:2]
    if raw in VERDICTS:
        if not state.get("last_task"):
            return _block("Greg checked: there's no /greg task in this session to judge.")
        append_log(log_path(data, env), {"v": 1, "session": session, "task": state["last_task"], "verdict": raw})
        return _block("Greg noted it.")
    if raw == "stats":
        return _block(stats_text(read_log(log_path(data, env))))
    if first == "feedback":
        return _feedback(data, env, tail.strip())
    secs = parse_time(first)
    rest = tail.strip() if secs else raw
    if not secs:
        secs = parse_time(env.get("GREG_DEADLINE", ""))
    if not secs or not rest:
        return _block(USAGE)
    return _start(data, env, state, payload, session, now, secs, "")


def _start(data: Path, env: dict, state: dict, payload: dict, session: str, now: float, secs: int,
           extra: str) -> dict | None:
    if state.get("task"):
        close_task(data, env, state, payload, now, "interrupted")
    mode = _mode(env)
    task = {"id": secrets.token_hex(6), "start": now, "deadline": now + secs, "mode": mode,
            "last_stop": None, "logged": False}
    save_state(data, session, {"task": task, "last_task": task["id"]})
    if mode == "off":
        return None
    ctx = f"Greg deadline {_clock(task['deadline'])} (local), {_span(secs)} after start."
    if mode == "stop":
        ctx += f" Greg blocks every tool call after {_clock(task['deadline'])}."
    ctx += extra
    return {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": ctx}}


def _countdown(task: dict, now: float, event: str) -> dict | None:
    if task["mode"] not in ("countdown", "stop"):
        return None
    left = task["deadline"] - now
    text = (f"Greg: {int(left) // 60}m {int(left) % 60}s left." if left > 0
            else f"Greg deadline passed {int(-left)} s ago.")
    return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}


def _pre_tool(task: dict, state: dict, payload: dict, now: float, data: Path, env: dict) -> dict | None:
    if task["mode"] != "stop" or now <= task["deadline"] or payload.get("tool_name") in ALLOW_LATE:
        return None
    out = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
           "permissionDecisionReason": f"Greg deadline {_clock(task['deadline'])} has passed. Greg now blocks every tool call."}}
    if now > task["deadline"] + GRACE_S:
        # Stop never fires after continue:false (spike item 10), so the task is logged here, once.
        if not task.get("logged"):
            close_task(data, env, state, payload, now, "cut")
            save_state(data, payload.get("session_id", ""), state)
        out.update({"continue": False, "stopReason": "Greg: deadline passed, turn ended."})
    return out


def handle(event: str, payload: dict, now: float, data: Path, env: dict) -> dict | None:
    out = _handle(event, payload, now, data, env)
    if out and env.get("GREG_AGENT") == "codex":  # ponytail: one rename at the edge beats a name in every message
        out = json.loads(json.dumps(out).replace("/greg", "$deadline-greg:greg"))
        out.pop("suppressOriginalPrompt", None)  # a Claude Code key: Codex fails the whole reply on it and runs the prompt
    return out


def _handle(event: str, payload: dict, now: float, data: Path, env: dict) -> dict | None:
    if event == "UserPromptSubmit":
        return _user_prompt(payload, now, data, env)
    state = load_state(data, payload.get("session_id", ""))
    task = state.get("task")
    if not task:
        return None
    if event in ("PostToolBatch", "PostToolUse"):  # Codex has no PostToolBatch: it counts down after each tool
        return _countdown(task, now, event)
    if event == "PreToolUse":
        return _pre_tool(task, state, payload, now, data, env)
    session = payload.get("session_id", "")
    if event == "Stop":
        if task.get("logged"):
            return None
        if payload.get("background_tasks"):  # paused, not done: a background job will wake the agent
            task["last_stop"] = now
            save_state(data, session, state)
            return None
        line = close_task(data, env, state, payload, now, "done")
        save_state(data, session, state)
        return {"systemMessage": _stop_line(line)}
    if event == "StopFailure":
        close_task(data, env, state, payload, now, "error")
        save_state(data, session, state)
    elif event == "SessionEnd":
        close_task(data, env, state, payload, now, "interrupted")
        _state_path(data, session).unlink(missing_ok=True)
    return None


def main() -> None:
    event = sys.argv[1] if len(sys.argv) > 1 else "?"
    env = dict(os.environ, GREG_AGENT=sys.argv[2]) if len(sys.argv) > 2 else dict(os.environ)  # codex | opencode
    data = Path(os.environ.get("CLAUDE_PLUGIN_DATA") or Path.home() / ".claude/plugins/data/deadline-greg")
    try:
        out = handle(event, json.loads(sys.stdin.read()), time.time(), data, env)
        if out:
            print(json.dumps(out))
    except Exception as e:  # fail open: the session must never break because of Greg
        try:
            data.mkdir(parents=True, exist_ok=True)
            with open(data / "errors", "a") as f:
                f.write(f"{round(time.time())} {event} {type(e).__name__}\n")
        except OSError:
            pass


if __name__ == "__main__":
    main()

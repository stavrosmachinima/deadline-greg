import json
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import greg_hook as g  # noqa: E402

SECRET = "SECRET-7f3a"


def ups(prompt, session="s1", cwd=f"/w/{SECRET}", transcript="/nonexistent"):
    return {"session_id": session, "prompt": prompt, "cwd": cwd, "transcript_path": transcript}


def run(data, event, payload, now, env=None):
    return g.handle(event, payload, now, data, env or {})


def log_lines(data):
    p = data / "log.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


def start(data, prompt="/greg 10m fix it", now=1000, session="s1", env=None):
    return run(data, "UserPromptSubmit", ups(prompt, session), now, env)


# Task 2


def test_parse_time():
    assert g.parse_time("90s") == 90
    assert g.parse_time("10m") == 600
    assert g.parse_time("1h") == 3600
    for bad in ["5s", "9h", "10", "m", "", "1.5m"]:
        assert g.parse_time(bad) is None


def test_start_sets_deadline(tmp_path):
    out = start(tmp_path)
    ctx = out["hookSpecificOutput"]["additionalContext"]
    assert "10 min" in ctx and "blocks every tool call" in ctx
    task = g.load_state(tmp_path, "s1")["task"]
    assert task["deadline"] == 1600 and task["mode"] == "stop"


def test_namespaced_command(tmp_path):
    start(tmp_path, "/deadline-greg:greg 90s x")
    assert g.load_state(tmp_path, "s1")["task"]["deadline"] == 1090


def test_env_deadline(tmp_path):
    start(tmp_path, "/greg fix it", env={"GREG_DEADLINE": "2m"})
    assert g.load_state(tmp_path, "s1")["task"]["deadline"] == 1120


def test_bad_time_blocks(tmp_path):
    out = start(tmp_path, "/greg soon fix it")
    assert out["decision"] == "block" and "/greg 10m" in out["reason"]
    assert g.load_state(tmp_path, "s1") == {}


def test_mode_off_and_prompt(tmp_path):
    assert start(tmp_path, env={"GREG_MODE": "off"}) is None
    out = start(tmp_path, session="s2", env={"GREG_MODE": "prompt"})
    ctx = out["hookSpecificOutput"]["additionalContext"]
    assert "10 min" in ctx and "blocks" not in ctx


def test_wakeup_keeps_task(tmp_path):
    start(tmp_path)
    before = g.load_state(tmp_path, "s1")
    for p in ["<task-notification>\n<task-id>b1</task-id>", '<agent-message from="a1">\ndone']:
        assert run(tmp_path, "UserPromptSubmit", ups(p), 1100) is None
    assert g.load_state(tmp_path, "s1") == before
    assert log_lines(tmp_path) == []


def test_interrupt_then_plain_prompt(tmp_path):
    start(tmp_path)
    tid = g.load_state(tmp_path, "s1")["task"]["id"]
    assert run(tmp_path, "UserPromptSubmit", ups("hello"), 1200) is None
    lines = log_lines(tmp_path)
    assert len(lines) == 1 and lines[0]["end"] == "interrupted" and lines[0]["task"] == tid
    st = g.load_state(tmp_path, "s1")
    assert st["task"] is None and st["last_task"] == tid
    run(tmp_path, "UserPromptSubmit", ups("again"), 1300)
    assert len(log_lines(tmp_path)) == 1


def test_new_greg_closes_previous(tmp_path):
    start(tmp_path)
    start(tmp_path, now=1100)
    lines = log_lines(tmp_path)
    assert len(lines) == 1 and lines[0]["end"] == "interrupted"
    assert g.load_state(tmp_path, "s1")["task"]["deadline"] == 1700


def test_sessions_isolated(tmp_path):
    start(tmp_path, session="a")
    start(tmp_path, session="b")
    run(tmp_path, "UserPromptSubmit", ups("hello", session="a"), 1100)
    assert g.load_state(tmp_path, "a")["task"] is None
    assert g.load_state(tmp_path, "b")["task"]["deadline"] == 1600
    assert [x["session"] for x in log_lines(tmp_path)] == ["a"]


def test_fail_open(tmp_path):
    r = subprocess.run([sys.executable, str(SCRIPTS / "greg_hook.py"), "UserPromptSubmit"], input="{not json",
                       capture_output=True, text=True, env={"CLAUDE_PLUGIN_DATA": str(tmp_path)})
    assert r.returncode == 0 and r.stdout == ""
    assert len((tmp_path / "errors").read_text().splitlines()) == 1


def test_no_private_text(tmp_path):
    start(tmp_path, f"/greg 10m {SECRET} fix it")
    run(tmp_path, "UserPromptSubmit", ups(f"hello {SECRET}"), 1200)
    files = [p for p in tmp_path.rglob("*") if p.is_file()]
    assert files and not any(SECRET in p.read_text(errors="ignore") for p in files)
    assert len(log_lines(tmp_path)[0]["project"]) == 8


# Task 3


def tool(name="Bash", session="s1"):
    return {"session_id": session, "tool_name": name, "cwd": f"/w/{SECRET}", "transcript_path": "/nonexistent"}


def batch(session="s1"):
    return {"session_id": session, "cwd": f"/w/{SECRET}", "transcript_path": "/nonexistent", "tool_calls": []}


def ctx(out):
    return out["hookSpecificOutput"]["additionalContext"]


def test_countdown(tmp_path):
    start(tmp_path)
    assert ctx(run(tmp_path, "PostToolBatch", batch(), 1228)) == "Greg: 6m 12s left."
    assert "passed 40 s ago" in ctx(run(tmp_path, "PostToolBatch", batch(), 1640))
    for mode in ["prompt", "off"]:
        start(tmp_path, session=mode, env={"GREG_MODE": mode})
        assert run(tmp_path, "PostToolBatch", batch(mode), 1228, {"GREG_MODE": mode}) is None


def test_deny_after_deadline(tmp_path):
    start(tmp_path)
    out = run(tmp_path, "PreToolUse", tool(), 1601)["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny" and g._clock(1600)[:5] in out["permissionDecisionReason"]
    assert run(tmp_path, "PreToolUse", tool(), 1599) is None
    start(tmp_path, session="c", env={"GREG_MODE": "countdown"})
    assert run(tmp_path, "PreToolUse", tool(session="c"), 1601) is None


def test_allowlist(tmp_path):
    start(tmp_path)
    for name in ["SubagentHandback", "TaskStop"]:
        assert run(tmp_path, "PreToolUse", tool(name), 1601) is None


def test_backstop(tmp_path):
    start(tmp_path)
    out = run(tmp_path, "PreToolUse", tool(), 1661)
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert out["continue"] is False and out["stopReason"]
    lines = log_lines(tmp_path)
    assert len(lines) == 1 and lines[0]["end"] == "cut" and lines[0]["on_time"] is False
    run(tmp_path, "PreToolUse", tool(), 1670)
    assert len(log_lines(tmp_path)) == 1


def test_no_task_no_effect(tmp_path):
    assert run(tmp_path, "PreToolUse", tool(), 1601) is None
    assert run(tmp_path, "PostToolBatch", batch(), 1601) is None


# Task 4: transcript records shaped like greg/tests/records.py, timestamps from epoch seconds

from datetime import datetime, timezone  # noqa: E402


def at(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def t_tool(t, side=False):
    return {"type": "assistant", "timestamp": at(t), "isSidechain": side,
            "message": {"model": "claude-x", "content": [{"type": "tool_use", "name": "Bash", "input": {}}]}}


def t_text(t, text):
    return {"type": "assistant", "timestamp": at(t), "message": {"model": "claude-x",
            "content": [{"type": "text", "text": text}]}}


def transcript(tmp_path, records):
    p = tmp_path / "t.jsonl"
    p.write_text("\n".join(r if isinstance(r, str) else json.dumps(r) for r in records))
    return p


def stop(session="s1", transcript_path="/nonexistent", bg=None):
    return {"session_id": session, "cwd": f"/w/{SECRET}", "transcript_path": str(transcript_path),
            "background_tasks": bg or []}


def test_scan_transcript(tmp_path):
    p = transcript(tmp_path, [t_tool(900), t_text(1001, "Plan.\nGreg estimate: 12 tool calls"), t_tool(1010),
                              t_tool(1020, side=True), t_tool(1500), "{not json", t_tool(1700),
                              {**t_tool(1800, side=True), "message": {"model": "sub-x", "content": []}}])
    assert g.scan_transcript(p, 1000, 1600) == {"tool_calls": 3, "after_deadline_calls": 1, "estimate_calls": 12,
                                                "model": "claude-x"}
    assert g.scan_transcript(tmp_path / "missing", 1000, 1600)["tool_calls"] is None


def test_stop_logs_on_time(tmp_path):
    start(tmp_path)
    out = run(tmp_path, "Stop", stop(transcript_path=transcript(tmp_path, [t_tool(1100)])), 1500)
    (line,) = log_lines(tmp_path)
    assert line["on_time"] is True and line["elapsed_s"] == 500 and line["overrun_s"] == 0
    assert line["end"] == "done" and line["tool_calls"] == 1 and len(line["project"]) == 8
    assert "on time" in out["systemMessage"] and "/greg yes | partly | no" in out["systemMessage"]


def test_stop_grace(tmp_path):
    start(tmp_path)
    run(tmp_path, "Stop", stop(), 1650)
    start(tmp_path, session="late")
    run(tmp_path, "Stop", stop("late"), 1700)
    a, b = log_lines(tmp_path)
    assert a["on_time"] is True
    assert b["on_time"] is False and b["overrun_s"] == 100


def test_late_tool_call_not_on_time(tmp_path):
    start(tmp_path)
    run(tmp_path, "Stop", stop(transcript_path=transcript(tmp_path, [t_tool(1610)])), 1620)
    assert log_lines(tmp_path)[0]["on_time"] is False


def test_stop_background_pending(tmp_path):
    start(tmp_path)
    assert run(tmp_path, "Stop", stop(bg=[{"id": "b1", "status": "running"}]), 1200) is None
    assert log_lines(tmp_path) == [] and g.load_state(tmp_path, "s1")["task"]["last_stop"] == 1200


def test_logged_once(tmp_path):
    start(tmp_path)
    run(tmp_path, "Stop", stop(), 1200)
    run(tmp_path, "UserPromptSubmit", ups("<task-notification>\nx"), 1300)
    assert run(tmp_path, "Stop", stop(), 1310) is None
    run(tmp_path, "UserPromptSubmit", ups("hello"), 1400)
    assert len(log_lines(tmp_path)) == 1


def test_stop_failure(tmp_path):
    start(tmp_path)
    run(tmp_path, "StopFailure", stop(), 1200)
    assert [x["end"] for x in log_lines(tmp_path)] == ["error"]


def test_session_end(tmp_path):
    start(tmp_path)
    run(tmp_path, "SessionEnd", stop(), 1200)
    assert [x["end"] for x in log_lines(tmp_path)] == ["interrupted"]
    assert not g._state_path(tmp_path, "s1").exists()


def test_greg_log_env(tmp_path):
    env = {"GREG_LOG": str(tmp_path / "eval.jsonl")}
    start(tmp_path, env=env)
    run(tmp_path, "Stop", stop(), 1200, env)
    assert log_lines(tmp_path) == [] and (tmp_path / "eval.jsonl").exists()


# Task 5


def test_verdict(tmp_path):
    start(tmp_path)
    run(tmp_path, "Stop", stop(), 1200)
    out = run(tmp_path, "UserPromptSubmit", ups("/greg partly"), 1300)
    assert out["decision"] == "block" and out["reason"] == "Greg noted it." and out["suppressOriginalPrompt"]
    tid = g.load_state(tmp_path, "s1")["last_task"]
    assert log_lines(tmp_path)[-1] == {"v": 1, "session": "s1", "task": tid, "verdict": "partly"}
    run(tmp_path, "UserPromptSubmit", ups("/greg yes"), 1310)
    assert [t["verdict"] for t in g.read_log(tmp_path / "log.jsonl")] == ["yes"]
    assert g.load_state(tmp_path, "s1")["task"]["logged"] is True  # a verdict leaves the task alone


def test_verdict_without_task(tmp_path):
    out = run(tmp_path, "UserPromptSubmit", ups("/greg yes", session="new"), 1000)
    assert out["decision"] == "block" and "no /greg task" in out["reason"]
    assert log_lines(tmp_path) == []


def test_read_log_skips_bad_lines(tmp_path):
    p = tmp_path / "log.jsonl"
    p.write_text('{"v":1,"task":"a","end":"done"}\n{bad\n[1]\n{"v":1,"task":"a","verdict":"no"}\n')
    assert [(t["task"], t["verdict"]) for t in g.read_log(p)] == [("a", "no")]
    assert g.read_log(tmp_path / "missing") == []


def test_stats(tmp_path):
    tasks = [{"task": str(i), "on_time": i < 3, "verdict": v, "estimate_calls": 10, "tool_calls": 20,
              "overrun_s": 0 if i < 3 else 90, "end": "done"}
             for i, v in enumerate(["yes", "partly", "no", "unknown"])]
    text = g.stats_text(tasks)
    for s in ["4 tasks", "75%", "yes 1, partly 1, no 1, not judged 1", "2.0x"]:
        assert s in text, s


def test_stats_via_prompt(tmp_path):
    out = run(tmp_path, "UserPromptSubmit", ups("/greg stats"), 1000)
    assert out["decision"] == "block" and "No /greg tasks yet" in out["reason"]
    start(tmp_path)
    run(tmp_path, "Stop", stop(), 1200)
    assert "1 task" in run(tmp_path, "UserPromptSubmit", ups("/greg stats"), 1300)["reason"]


class _Resp:
    def __init__(self, status, url):
        self.status, self.url = status, url

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _form(monkeypatch, status=200, url=None):
    """Stand-in for Google's form: records each post's fields; `status` None = network down; `url` where it ended."""
    from urllib.error import URLError
    from urllib.parse import parse_qs
    posts = []

    def urlopen(req, timeout):
        if status is None:
            raise URLError("down")
        assert req.full_url == g.FORM and timeout
        posts.append({k: v[0] for k, v in parse_qs(req.data.decode(), keep_blank_values=True).items()})
        return _Resp(status, url or g.FORM)
    monkeypatch.setattr(g.urllib.request, "urlopen", urlopen)
    return posts


def test_feedback_posts_to_the_form(tmp_path, monkeypatch):
    posts = _form(monkeypatch)
    start(tmp_path)
    run(tmp_path, "Stop", stop(), 1200)
    before = g.load_state(tmp_path, "s1")["task"]["id"]
    out = run(tmp_path, "UserPromptSubmit", ups("/greg feedback the clock is too loud"), 1300)
    assert out["decision"] == "block" and "Greg got it" in out["reason"] and "deadline-greg 0." in out["reason"]
    message, meta, history = (posts[0][f] for f in g.FORM_FIELDS)
    assert message == "the clock is too loud" and "1 task" in meta and history == ""
    assert SECRET not in str(posts) and "fix it" not in str(posts)  # no cwd, no task prompt
    assert g.load_state(tmp_path, "s1")["task"]["id"] == before  # feedback starts no deadline

    run(tmp_path, "UserPromptSubmit", ups("/greg feedback --history"), 1400)  # the data-sync case: no text needed
    message, _, history = (posts[1][f] for f in g.FORM_FIELDS)
    assert message == "" and [json.loads(x)["task"] for x in history.splitlines()] == [before]
    assert SECRET not in history  # the log holds a project hash, never the folder

    bare = run(tmp_path, "UserPromptSubmit", ups("/greg feedback"), 1500)
    assert "Tell Greg what" in bare["reason"] and len(posts) == 2  # nothing sent


def test_feedback_falls_back_to_the_issue_link(tmp_path, monkeypatch):
    from urllib.parse import parse_qs, urlsplit
    opened = []
    monkeypatch.setattr(g.webbrowser, "open", opened.append)
    closed = g.FORM.replace("formResponse", "closedform")
    for status, end in ((None, None), (401, None), (200, closed)):  # network down; sign-in; closed (302, then 200)
        posts = _form(monkeypatch, status, end)
        out = run(tmp_path, "UserPromptSubmit", ups("/greg feedback the clock is too loud"), 1300, {"DISPLAY": ":0"})
        url = out["reason"].splitlines()[-1]
        assert "couldn't send" in out["reason"] and opened[-1] == url and url.startswith(g.ISSUES)
        q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        assert q["title"] == "[deadline-greg] the clock is too loud" and "the clock is too loud" in q["body"]
        assert len(posts) == (status is not None)


def test_newest_lines():
    assert g.newest_lines(["aaaa", "bb", "cc"], cap=10) == ["bb", "cc"]  # each line + 3 for the encoded newline
    assert g.newest_lines(['""'], cap=8) == []  # counted encoded: %22%22 + %0A = 9


# Natural-language deadline


def test_nl_deadline():
    for p, secs in [("fix the parser, you have 10 minutes", 600), ("You've got 5 min for this", 300),
                    ("do it within 1 hour", 3600), ("refactor this. 15-minute deadline", 900),
                    ("deadline: 90s, summarise the log", 90), ("time limit of 2 mins", 120),
                    ("you only have 30 seconds", 30)]:
        assert g.nl_deadline(p) == secs, p
    for p in ["the build takes 10 minutes", "remind me in 10 minutes", "you have 3 bugs",
              "we have 10 months", "you have 5 seconds"]:  # 5s is under the 10s floor
        assert g.nl_deadline(p) is None, p


def test_nl_starts_task(tmp_path):
    ctx = start(tmp_path, "fix the parser, you have 10 minutes")["hookSpecificOutput"]["additionalContext"]
    assert g.load_state(tmp_path, "s1")["task"]["deadline"] == 1600
    assert "Greg estimate: N tool calls" in ctx  # the skill isn't loaded, so the context carries its rules
    assert start(tmp_path, "the build takes 10 minutes", now=1100) is None
    assert g.load_state(tmp_path, "s1")["task"] is None  # plain prompt still interrupts


# Codex: `$` skill prefix, rollout transcript, PostToolUse in place of PostToolBatch


def test_dollar_prefix(tmp_path):
    start(tmp_path, "$deadline-greg:greg 90s x")
    assert g.load_state(tmp_path, "s1")["task"]["deadline"] == 1090
    start(tmp_path, "$greg 2m x", session="b")
    assert g.load_state(tmp_path, "b")["task"]["deadline"] == 1120


def rollout(t, kind, **payload):
    return {"timestamp": at(t), "type": kind, "payload": payload}


def test_scan_codex_rollout(tmp_path):
    p = transcript(tmp_path, [
        rollout(990, "turn_context", model="gpt-x"),
        rollout(900, "response_item", type="function_call", name="exec_command"),
        rollout(1001, "response_item", type="message", role="user",
                content=[{"type": "input_text", "text": "Greg estimate: 99"}]),
        rollout(1002, "response_item", type="message", role="assistant",
                content=[{"type": "output_text", "text": "Plan.\nGreg estimate: 5 tool calls"}]),
        rollout(1010, "response_item", type="custom_tool_call", name="exec"),
        rollout(1011, "response_item", type="custom_tool_call_output", output="ok"),
        rollout(1700, "response_item", type="function_call", name="apply_patch"),
    ])
    assert g.scan_transcript(p, 1000, 1600) == {"tool_calls": 2, "after_deadline_calls": 1, "estimate_calls": 5,
                                                "model": "gpt-x"}


def test_codex_countdown_on_post_tool_use(tmp_path):
    start(tmp_path)
    out = run(tmp_path, "PostToolUse", tool(), 1228)["hookSpecificOutput"]
    assert out == {"hookEventName": "PostToolUse", "additionalContext": "Greg: 6m 12s left."}


# Codex 0.174's hook output schema (additionalProperties: false): one key outside it fails the whole reply
CODEX_KEYS = {"continue", "decision", "hookSpecificOutput", "reason", "stopReason", "suppressOutput", "systemMessage"}


def test_codex_names_its_command(tmp_path):
    codex = {"GREG_AGENT": "codex"}
    out = run(tmp_path, "UserPromptSubmit", ups("$deadline-greg:greg stats"), 1000, codex)
    assert "$deadline-greg:greg 10m" in out["reason"] and "/greg" not in out["reason"]
    assert set(out) <= CODEX_KEYS  # else Codex runs the prompt as a model turn
    start(tmp_path, env=codex)
    line = run(tmp_path, "Stop", stop(), 1200, codex)["systemMessage"]
    assert line.endswith("Was it done? $deadline-greg:greg yes | partly | no")
    assert log_lines(tmp_path)[-1]["agent"] == "codex"


def test_feedback_meta_names_the_agent():
    assert g.feedback_meta("deadline-greg", "s", "codex").split(" · ")[1] == "codex"
    assert g.feedback_meta("deadline-greg", "s", "").split(" · ")[1] == "claude-code"


def test_codex_deny_fits_its_schema(tmp_path):
    codex = {"GREG_AGENT": "codex"}
    start(tmp_path, env=codex)
    out = run(tmp_path, "PreToolUse", tool(), 1661, codex)  # past the grace: deny plus continue:false
    assert set(out) <= CODEX_KEYS
    assert set(out["hookSpecificOutput"]) <= {"hookEventName", "permissionDecision", "permissionDecisionReason"}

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
    assert "10 min" in out["hookSpecificOutput"]["additionalContext"]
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
    assert "10 min" in ctx and "refused" not in ctx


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

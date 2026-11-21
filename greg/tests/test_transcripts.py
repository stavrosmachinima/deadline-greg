import dataclasses
from pathlib import Path

from greg.transcripts import Turn, default_root, load_turns
from records import T0, write_fixture


def test_load_turns_fixture(tmp_path):
    write_fixture(tmp_path)
    t0 = T0.timestamp()
    assert load_turns(tmp_path) == [
        Turn(0, t0 + 0, 9.0, (2.0,), 3.0, False),          # sidechain tool ignored, turn_duration wins
        Turn(0, t0 + 100, 26.0, (2.0, 15.0), 10.0, False), # compaction, notification: same task; timers summed
        Turn(0, t0 + 200, 62.0, (1.0,), 59.0, True),       # no turn_duration: last event minus start
        Turn(1, t0 + 1000, 30.0, (4.0,), 20.0, False),     # slash command is a prompt; injected tags are not
    ]                                                      # interrupted, sub-1s and subagent tasks dropped


def test_turn_has_no_text_fields():
    assert {f.type for f in dataclasses.fields(Turn)} <= {int, float, bool, tuple[float, ...]}


def test_missing_root_gives_no_turns(tmp_path):
    assert load_turns(tmp_path / "nope") == []


def test_default_root(monkeypatch, tmp_path):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    assert default_root() == tmp_path / "projects"
    monkeypatch.delenv("CLAUDE_CONFIG_DIR")
    assert default_root() == Path.home() / ".claude" / "projects"

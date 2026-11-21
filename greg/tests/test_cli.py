import socket

from greg.cli import main
from records import prompt, reply, result, tool, write, write_fixture


def sixty_tasks(root):
    items = []
    for i in range(60):
        s = i * 600
        items += [prompt(s, "SECRET-PROMPT-7f3a"), tool(s + 2), result(s + 10), reply(s + 20 + i)]
    write(root / "-home-alice-secret-proj" / "s.jsonl", items)


def test_card_and_share_hold_no_text_and_use_no_network(tmp_path, capsys, monkeypatch):
    def no_net(*a, **k): raise AssertionError("network used")
    monkeypatch.setattr(socket.socket, "connect", no_net)
    sixty_tasks(tmp_path)
    assert main(["audit", "--root", str(tmp_path)]) == 0
    assert main(["audit", "--share", "--root", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "Deadline Greg audit" in out and "**My Claude Code tasks" in out
    for leak in ("SECRET", "alice", str(tmp_path)):
        assert leak not in out


def test_share_prints_only_the_snippet(tmp_path, capsys):
    sixty_tasks(tmp_path)
    main(["audit", "--share", "--root", str(tmp_path)])
    assert capsys.readouterr().out.startswith("**My Claude Code tasks")


def test_no_transcripts(tmp_path, capsys):
    assert main(["audit", "--root", str(tmp_path / "nope")]) == 1
    o = capsys.readouterr()
    assert o.out == "" and o.err.startswith(f"Greg found no Claude Code transcripts in {tmp_path / 'nope'}.")
    assert "set CLAUDE_CONFIG_DIR or pass --root" in o.err


def test_too_few_tasks(tmp_path, capsys):
    write_fixture(tmp_path)                       # 4 tasks, 1 asked a question: 3 kept
    assert main(["audit", "--root", str(tmp_path)]) == 1
    o = capsys.readouterr()
    assert o.out == "" and "Greg needs at least 50 finished tasks to say anything honest. Found 3." in o.err

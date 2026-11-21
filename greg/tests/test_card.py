import dataclasses
import re
from datetime import datetime

from greg.audit import Summary, card, fmt_dur, fmt_span, share

REAL = Summary(n=995, left_out=141, projects=34,
               first=datetime(2026, 10, 10, 12).timestamp(), last=datetime(2026, 11, 21, 12).timestamp(),
               p50=43.0, p90=402.0, longest=5382.0,
               running=((30, 0.59, 74.0, 576.0), (60, 0.41, 126.0, 732.0), (120, 0.26, 198.0, 846.0),
                        (300, 0.14, 228.0, 1110.0), (600, 0.06, 294.0, 1602.0)),
               t50=3, t90=24, s50=13.0, s90=27.0, eta=444.0, n_test=299, coverage=0.950, ratio=15.5)


def test_fmt_dur():
    assert [fmt_dur(x) for x in (43, 89.4, 90, 390, 5382, 5400)] == ["43 s", "89 s", "1.5 min", "6.5 min", "89.7 min", "1.5 h"]


def test_fmt_span():
    a, b = datetime(2026, 10, 10, 12).timestamp(), datetime(2026, 11, 21, 12).timestamp()
    assert fmt_span(a, b) == "10 Oct to 21 Nov 2026"
    assert fmt_span(datetime(2025, 12, 30, 12).timestamp(), b) == "30 Dec 2025 to 21 Nov 2026"


def test_card_real():
    out = card(REAL)
    assert out.splitlines()[0] == "Deadline Greg audit of your Claude Code tasks"
    assert "995 tasks in 34 projects, 10 Oct to 21 Nov 2026" in out
    assert "141 more left out: they probably waited on you (a question, or 10+ silent minutes)" in out
    assert re.search(r"typical\s+43 s\n", out)
    assert re.search(r"1 in 10 takes over\s+6\.7 min\s+\(9\.3x the typical task\)", out)
    assert re.search(r"longest\s+89\.7 min", out)
    assert re.search(r"still running after\s+share of tasks\s+typical time left\s+1 in 10 needs over", out)
    assert re.search(r"5 min\s+14%\s+3\.8 min\s+18\.5 min", out)
    assert "The longer a task has run, the more time it still needs." in out
    assert re.search(r"tool calls per task\s+typical 3\s+1 in 10 over 24\s+\(8\.0x\)", out)
    assert re.search(r"time per tool call\s+typical 13 s\s+1 in 10 over 27 s\s+\(2\.1x\)", out)
    assert "The number of steps varies more than the time each step takes." in out
    assert "A 90% ETA from your history says 7.4 min, whatever the task." in out
    assert "On your latest 299 tasks it held 95% of the time (goal: 90%)." in out
    assert "For the median task it was 15.5x the real time." in out
    assert "Honest, but too wide to plan with." in out
    assert out.rstrip().endswith("Read on this machine. Nothing was sent anywhere.\nShare an anonymous summary: greg audit --share")
    assert "—" not in out


def test_card_conditional_lines_off():
    out = card(dataclasses.replace(REAL, left_out=0, running=((30, 0.5, 20.0, 100.0),), s50=None, s90=None, ratio=3.0))
    assert "Once a task is running" in out and "more time it still needs" not in out  # 20 s left < 43 s typical
    for gone in ("left out", "time per tool call", "steps varies", "too wide"):
        assert gone not in out
    assert "Once a task is running" not in card(dataclasses.replace(REAL, running=()))
    assert "too wide" not in card(dataclasses.replace(REAL, coverage=0.80))   # not honest: don't say so
    assert "too wide" in card(dataclasses.replace(REAL, coverage=0.85))
    assert "995 tasks in 1 project, " in card(dataclasses.replace(REAL, projects=1))


def test_card_step_columns_line_up():
    lines = card(REAL).splitlines()
    a, b = (next(l for l in lines if l.lstrip().startswith(k)) for k in ("tool calls per task", "time per tool call"))
    assert a.index("1 in 10 over") == b.index("1 in 10 over") and a.index("(") == b.index("(")


def test_share_real():
    out = share(REAL)
    assert out.startswith("**My Claude Code tasks, timed by [Deadline Greg](https://github.com/stavrosmachinima/deadline-greg)**: 995 tasks over 43 days")
    for line in ("| time per task | 43 s | 6.7 min |", "| time left once past 10 min | 4.9 min | 26.7 min |",
                 "| tool calls per task | 3 | 24 |", "| time per tool call | 13 s | 27 s |",
                 "A 90% ETA quoted up front held 95% of the time and was 15.5x the real time for the median task.",
                 "<sub>Made with `greg audit --share`: aggregate numbers, computed on my machine.</sub>"):
        assert line in out
    assert "projects" not in out and "Oct" not in out

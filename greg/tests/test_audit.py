import pytest

from greg.audit import NotEnoughTasks, q, summarize
from greg.transcripts import Turn

BASE = 1_700_000_000.0


def mk(i, dur, tools, gap=5.0, asked=False):
    return Turn(i % 3, BASE + i * 3600, dur, tuple(float(k) for k in range(tools)), gap, asked)


def synthetic():
    m = [(i * 37) % 100 for i in range(100)]
    kept = [mk(i, 10.0 * (m[i] + 1), m[i] // 10) for i in range(100)]
    waited = [mk(100 + i, 50.0, 1, gap=700.0) for i in range(5)] + [mk(105 + i, 50.0, 1, asked=True) for i in range(3)]
    return kept + waited


def test_summarize_synthetic():
    s = summarize(synthetic())
    assert (s.n, s.left_out, s.projects) == (100, 8, 3)
    assert (s.first, s.last) == (BASE, BASE + 99 * 3600)
    assert (s.p50, s.p90, s.longest) == (510.0, 910.0, 1000.0)
    assert s.running == ((30, pytest.approx(0.97), 490.0, 890.0), (60, pytest.approx(0.94), 480.0, 860.0),
                         (120, pytest.approx(0.88), 450.0, 810.0), (300, pytest.approx(0.70), 360.0, 640.0),
                         (600, pytest.approx(0.40), 210.0, 370.0))   # 1200: nobody still running
    assert (s.t50, s.t90, s.s50, s.s90) == (5, 9, 110.0, 120.0)
    assert (s.eta, s.n_test) == (920.0, 30)
    assert s.coverage == pytest.approx(28 / 30)
    assert s.ratio == pytest.approx(1.7879, abs=1e-4)


def test_q_is_conformal_rank():
    assert q(list(range(1, 11)), 0.9) == 10 and q(list(range(1, 101)), 0.5) == 51


def test_not_enough_tasks():
    turns = [mk(i, 30.0, 1) for i in range(49)] + [mk(49 + i, 30.0, 1, gap=700.0) for i in range(10)]
    with pytest.raises(NotEnoughTasks) as e:
        summarize(turns)
    assert e.value.n == 49


def test_no_task_with_three_tool_calls():
    s = summarize([mk(i, 30.0 + i, 0) for i in range(60)])
    assert (s.t50, s.s50, s.s90) == (0, None, None)

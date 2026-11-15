import math

from app.timing import SAFETY, decide, next_stage, quote, reserve, stage_cost

# p90 seconds per op
CAL = {"subagent": 20.0, "lead": 6.0, "verify": 10.0, "synth": 15.0,
       "critique": 8.0, "revise": 10.0, "deliver": 2.0}


def st(**kw):
    s = {"rounds": 0, "verified": False, "synthesized": False, "reviewed": False, "exhausted": False}
    s.update(kw)
    return s


def test_round_cost_scales_with_waves_not_questions():
    # 10 questions, cap 4 -> 3 waves of sub-agents
    assert stage_cost("round1", 10, CAL, 4) == 3 * 20.0 * SAFETY
    # follow-up round also pays for the lead call
    assert stage_cost("round", 10, CAL, 4) == (6.0 + 3 * 20.0) * SAFETY
    # breadth is free while under the cap
    assert stage_cost("round1", 3, CAL, 32) == stage_cost("round1", 30, CAL, 32)


def test_reserve_is_max_of_5s_and_3_percent():
    assert reserve(60) == 5.0
    assert reserve(1000) == 30.0


def test_quote_levels_ordered_and_min_rec():
    q = quote(6, "standard", CAL, 32)
    pl = q["per_level_s"]
    assert pl["quick"] < pl["standard"] < pl["deep"]
    assert q["minimum_s"] == pl["standard"]
    assert q["recommended_s"] == pl["deep"]
    q = quote(6, "deep", CAL, 32)
    assert q["minimum_s"] == q["recommended_s"] == q["per_level_s"]["deep"]


def test_quote_includes_reserve_consistent_with_deadline():
    q = quote(6, "quick", CAL, 32)
    base = (20.0 + 15.0 + 2.0) * SAFETY
    expected = max(base + 5, base / 0.97)
    # rounded up to the next 5 s step, strictly above: running "at minimum" always has some slack
    assert expected < q["per_level_s"]["quick"] <= expected + 5
    assert q["per_level_s"]["quick"] % 5 == 0
    # a deadline equal to the quoted number leaves at least the reserve
    D = q["per_level_s"]["quick"]
    assert base + reserve(D) <= D + 1e-9


def test_decide_three_cases():
    q = quote(6, "standard", CAL, 32)
    mn, rec = q["minimum_s"], q["recommended_s"]
    assert decide(q, "standard", rec + 100) == "deep"        # D >= recommended: highest that fits
    assert decide(q, "standard", (mn + rec) / 2) == "standard"  # between: min_level
    assert decide(q, "standard", mn - 1) is None              # below minimum: refuse
    # never start below min_level even if a lower level would fit
    assert decide(q, "standard", q["per_level_s"]["quick"] + 1) is None


def test_next_stage_first_round_is_mandatory():
    assert next_stage(1.0, st(), 6, CAL, 32) == "round"


def test_next_stage_ahead_buys_more_rounds_up_to_three():
    assert next_stage(1000, st(rounds=1), 6, CAL, 32) == "round"
    assert next_stage(1000, st(rounds=2), 6, CAL, 32) == "round"
    assert next_stage(1000, st(rounds=3), 6, CAL, 32) == "verify"


def test_next_stage_no_round_when_lead_found_nothing():
    assert next_stage(1000, st(rounds=1, exhausted=True), 6, CAL, 32) == "verify"


def test_next_stage_behind_prefers_verify_over_round_then_skips_to_synth():
    tail = (15.0 + 2.0) * SAFETY + 5
    verify = 10.0 * SAFETY
    rnd = (6.0 + 20.0) * SAFETY
    # fits round + verify + tail -> round
    assert next_stage(rnd + verify + tail + 1, st(rounds=1), 6, CAL, 32) == "round"
    # fits verify + tail but not round + verify -> verify
    assert next_stage(verify + tail + 1, st(rounds=1), 6, CAL, 32) == "verify"
    # fits only tail -> synth
    assert next_stage(tail - 1, st(rounds=1), 6, CAL, 32) == "synth"
    # verified -> no more rounds, synth
    assert next_stage(1000, st(rounds=1, verified=True), 6, CAL, 32) == "synth"


def test_next_stage_after_synth_review_only_if_it_fits():
    review = (8.0 + 10.0) * SAFETY
    tail = 2.0 * SAFETY + 5
    s = st(rounds=2, verified=True, synthesized=True)
    assert next_stage(review + tail + 1, s, 6, CAL, 32) == "review"
    assert next_stage(review + tail - 1, s, 6, CAL, 32) == "deliver"
    assert next_stage(1000, {**s, "reviewed": True}, 6, CAL, 32) == "deliver"


def test_next_stage_stops_at_target_level():
    # deliver early: a generous deadline does not buy stages beyond the quoted level
    assert next_stage(1000, st(rounds=1), 6, CAL, 32, target="quick") == "synth"
    assert next_stage(1000, st(rounds=2), 6, CAL, 32, target="standard") == "verify"
    done = st(rounds=2, verified=True, synthesized=True)
    assert next_stage(1000, done, 6, CAL, 32, target="standard") == "deliver"
    assert next_stage(1000, done, 6, CAL, 32, target="deep") == "review"

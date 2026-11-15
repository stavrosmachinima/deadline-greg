from app import calibration


def test_p90_conformal_rank_and_defaults(tmp_path, monkeypatch):
    monkeypatch.setattr(calibration, "PATH", tmp_path / "cal.json")
    monkeypatch.setattr(calibration, "_samples", {})
    for s in range(1, 11):
        calibration.record("synth", float(s))
    t = calibration.table()
    assert t["synth"] == 10.0  # rank ceil(0.9 * 11) = 10, not nearest-rank 9
    assert t["lead"] == calibration.DEFAULTS["lead"]  # unmeasured op falls back
    assert calibration.measured() == ["synth"]
    # keeps only the last KEEP
    for _ in range(calibration.KEEP + 10):
        calibration.record("synth", 1.0)
    assert calibration.table()["synth"] == 1.0
    # persisted
    monkeypatch.setattr(calibration, "_samples", calibration._load())
    assert len(calibration._samples["synth"]) == calibration.KEEP


def test_p90_rank_covers_90_percent_of_new_samples(monkeypatch):
    # exchangeable samples: P(new <= k-th smallest) = k / (n + 1); need >= 0.9
    monkeypatch.setattr(calibration, "_samples", {"x": [float(i) for i in range(1, 51)]})
    assert calibration.pct("x", 0.9) == 46.0  # 46/51 = 0.902 (nearest rank gave 45: 0.882)
    monkeypatch.setattr(calibration, "_samples", {"x": [1.0, 2.0, 3.0]})
    assert calibration.pct("x", 0.9) == 3.0  # too few samples for the rank: fall back to the max

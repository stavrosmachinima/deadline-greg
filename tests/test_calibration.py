from app import calibration


def test_p90_nearest_rank_and_defaults(tmp_path, monkeypatch):
    monkeypatch.setattr(calibration, "PATH", tmp_path / "cal.json")
    monkeypatch.setattr(calibration, "_samples", {})
    for s in range(1, 11):
        calibration.record("synth", float(s))
    t = calibration.table()
    assert t["synth"] == 9.0
    assert t["lead"] == calibration.DEFAULTS["lead"]  # unmeasured op falls back
    assert calibration.measured() == ["synth"]
    # keeps only the last 50
    for _ in range(60):
        calibration.record("synth", 1.0)
    assert calibration.table()["synth"] == 1.0
    # persisted
    monkeypatch.setattr(calibration, "_samples", calibration._load())
    assert len(calibration._samples["synth"]) == 50

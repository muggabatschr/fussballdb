from fussballdb.api import _momentum_phases


def test_momentum_phases():
    data = [[m, 40] for m in range(1, 16)] + [[m, -40] for m in range(16, 31)] + [[45.5, 5], [90, -5], [93, -20]]
    out = _momentum_phases(data)
    assert [p["minuten"] for p in out] == ["1.–15.", "16.–30.", "31.–45.", "76.–90."]
    assert [p["drueckt"] for p in out] == ["Heim", "Gast", "ausgeglichen", "Gast"]
    assert out[3]["mittel"] in (-12, -13)
    assert _momentum_phases(None) is None


def test_played_minutes():
    from fussballdb.api import _played_minutes

    assert _played_minutes({"raus": None}, True) == 90
    assert _played_minutes({"raus": 63}, True) == 63
    assert _played_minutes({"rein": 70}, False) == 20
    assert _played_minutes({"rein": None}, False) == 0

import pandas as pd

from fussballdb.features.kickbase_lineup import best_lineup, current_lineup, swaps


def _p(i, pos, pts, ausfall=None):
    return {"player_id": i, "name": f"S{i}", "position": pos, "team_name": "X", "kb_punkte": pts, "einsatz": 1.0,
            "gegner": ["Y"], "ausfall": ausfall}


def test_best_formation_and_injured_players():
    squad = pd.DataFrame([_p(1, "TW", 50), _p(2, "TW", 40)]
                         + [_p(10 + i, "ABW", 60 - i) for i in range(5)]
                         + [_p(20 + i, "MF", 70 - i) for i in range(4)]
                         + [_p(30 + i, "ST", 100 - i) for i in range(3)] + [_p(40, "ST", 200, "injury")])
    res = best_lineup(squad)
    # 3 starke Stürmer, 4 Mittelfeldspieler, 3 Abwehr schlagen jede Formation mit mehr Abwehr
    assert res["formation"] == "3-4-3"
    assert len(res["elf"]) == 11 and {"S1"} <= {x["name"] for x in res["elf"]}
    assert "S40" not in {x["name"] for x in res["elf"]}
    assert res["ausfaelle"][0]["name"] == "S40"


def player(pid, pos, pts, ausfall=None, lo=None, mw=10e6, preis=None):
    return {"player_id": pid, "name": f"P{pid}", "position": pos, "team_name": "X", "kb_punkte": pts,
            "einsatz": 1.0, "gegner": ["Y"], "ausfall": ausfall, "lineup_pos": lo, "marktwert": mw,
            "markt_preis": preis}


def squad():
    rows = [player(1, "TW", 50, lo=0)] + [player(10 + i, "ABW", 40, lo=1 + i) for i in range(4)]
    rows += [player(20 + i, "MF", 60, lo=5 + i) for i in range(4)] + [player(30, "ST", 70, lo=9)]
    rows += [player(31, "ST", 0, ausfall="injury", lo=10)]
    return pd.DataFrame(rows)


def test_empty_slot_when_not_enough_fit_players():
    out = best_lineup(squad())
    assert out["formation"] and sum(out["fehlt"].values()) == 1  # nur 10 fitte Feldspieler + Torwart


def test_current_lineup_counts_injured_as_zero():
    now = current_lineup(squad())
    assert now["formation"] == "4-4-2" and now["punkte"] == 50 + 160 + 240 + 70


def test_swap_can_change_formation_and_respects_budget():
    market = pd.DataFrame([player(40, "ST", 80, preis=5e6), player(41, "ST", 90, preis=50e6)])
    out = swaps(squad(), market, money=0.0, max_players=12)
    assert out and out[0]["kauf"] == "P40"  # P41 wäre besser, ist aber selbst mit zwei Verkäufen nicht bezahlbar
    assert all(s["budget_danach"] >= 0 for s in out)


def test_buy_without_sale_and_two_sales():
    market = pd.DataFrame([player(40, "ST", 80, preis=5e6), player(41, "ST", 95, preis=25e6)])
    # genug Geld und ein freier Platz: P40 ohne Verkauf (füllt die leere Stelle)
    out = swaps(squad(), market, money=6e6, max_players=13)
    p40 = next(s for s in out if s["kauf"] == "P40")
    assert p40["verkaeufe"] == [] and p40["budget_danach"] == 1e6
    # P41 kostet 25 Mio: 6 Mio Budget + zwei Verkäufe zu je 10 Mio reichen, einer nicht
    p41 = next(s for s in out if s["kauf"] == "P41")
    assert len(p41["verkaeufe"]) == 2 and p41["budget_danach"] >= 0


def test_balance_negative_budget_with_least_loss():
    from fussballdb.features.kickbase_lineup import balance

    sq = squad()
    sq.loc[sq["player_id"] == 31, "marktwert"] = 3e6  # verletzt, kostet keine Punkte
    out = balance(sq, -2e6)
    assert [v["name"] for v in out["verkaeufe"]] == ["P31"] and out["weniger_punkte"] == 0
    assert balance(sq, 1e6) is None


def test_match_for_uses_team_and_checks_score():
    from datetime import date

    from fussballdb.ingest.kickbase import _match_for

    d = date(2026, 11, 29)
    matches = {(d, 1): (10, 1, 2), (d, 2): (10, 1, 2), (d, 3): (11, 1, 2), (date(2026, 12, 5), 1): (12, None, None)}
    assert _match_for(matches, d, 1, 1, 2) == 10  # gleiches Ergebnis wie Spiel 11 am selben Tag: trotzdem eindeutig
    assert _match_for(matches, d, 3, 1, 2) == 11
    assert _match_for(matches, d, 1, 0, 0) is None  # Spieler war damals bei einem anderen Verein
    assert _match_for(matches, date(2026, 12, 5), 1, 2, 0) == 12  # Ergebnis noch nicht importiert
    assert _match_for(matches, d, 4, 1, 2) is None

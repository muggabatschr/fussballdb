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


def test_injured_player_fills_gap_instead_of_empty_slot():
    out = best_lineup(squad())  # nur 10 fitte Feldspieler + Torwart, dazu ein verletzter Stürmer
    assert out["fehlt"] == {} and len(out["elf"]) == 11
    filler = [p for p in out["elf"] if p["lueckenfueller"]]
    assert [p["name"] for p in filler] == ["P31"] and filler[0]["kb_punkte"] == 0
    assert out["formation"].endswith("-2")  # der Verletzte steht im Sturm, also zwei Stürmer


def test_empty_slot_costs_100():
    sq = squad()
    sq = sq[sq["player_id"] != 31]  # ohne Lückenfüller: ein Platz bleibt leer
    out = best_lineup(sq)
    assert sum(out["fehlt"].values()) == 1 and out["punkte"] == 50 + 160 + 240 + 70 - 100


def test_current_lineup_counts_injured_as_zero():
    now = current_lineup(squad())
    assert now["formation"] == "4-4-2" and now["punkte"] == 50 + 160 + 240 + 70 and now["leer"] == 0


def test_swap_can_change_formation_and_respects_budget():
    market = pd.DataFrame([player(40, "ST", 80, preis=5e6), player(41, "ST", 90, preis=50e6)])
    out = swaps(squad(), market, money=0.0, max_players=12)
    assert out and out[0]["kauf"] == "P40"  # P41 wäre besser, ist aber selbst mit zwei Verkäufen nicht bezahlbar
    assert all(s["budget_danach"] >= 0 for s in out)


def test_buy_without_sale_and_two_sales():
    market = pd.DataFrame([player(40, "ST", 80, preis=5e6), player(41, "ST", 95, preis=25e6)])
    # zwei Bankspieler mit wenig Punkten, deren Verkauf der Elf nichts kostet
    sq = pd.concat([squad(), pd.DataFrame([player(50, "ABW", 5), player(51, "ABW", 5)])])
    # genug Geld und ein freier Platz: P40 ohne Verkauf (ersetzt den verletzten Lückenfüller)
    out = swaps(sq, market, money=6e6, max_players=15)
    p40 = next(s for s in out if s["kauf"] == "P40")
    assert p40["verkaeufe"] == [] and p40["budget_danach"] == 1e6
    # P41 kostet 25 Mio: 6 Mio Budget + zwei Verkäufe zu je 10 Mio reichen, einer nicht
    p41 = next(s for s in out if s["kauf"] == "P41")
    assert len(p41["verkaeufe"]) == 2 and p41["budget_danach"] >= 0


def test_balance_negative_budget_with_least_loss():
    from fussballdb.features.kickbase_lineup import balance

    sq = pd.concat([squad(), pd.DataFrame([player(50, "MF", 0, ausfall="injury", mw=3e6)])])
    out = balance(sq, -2e6)  # zwei Verletzte, einer reicht als Lückenfüller: den mit dem höheren Erlös verkaufen
    assert [v["name"] for v in out["verkaeufe"]] == ["P31"] and out["weniger_punkte"] == 0
    assert balance(sq, 1e6) is None
    # nur elf Spieler: jeder Verkauf risse eine Lücke
    assert balance(squad(), -2e6)["verkaeufe"] == []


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


def test_swap_never_leaves_empty_slot():
    # Torwart verkaufen und Stürmer kaufen brächte rechnerisch mehr, ließe aber das Tor leer
    sq = squad()
    sq.loc[sq["player_id"] == 1, "marktwert"] = 30e6
    market = pd.DataFrame([player(40, "ST", 200, preis=25e6)])
    out = swaps(sq, market, money=0.0, max_players=12)
    assert all(1 not in [v["id"] for v in s["verkaeufe"]] for s in out)


def test_balance_keeps_full_eleven():
    from fussballdb.features.kickbase_lineup import balance

    sq = squad()
    sq = sq[sq["player_id"] != 31]
    sq.loc[sq["player_id"] == 1, "marktwert"] = 30e6  # einziger Torwart, teuer
    out = balance(sq, -2e6)
    assert all(v["position"] != "TW" for v in out["verkaeufe"])


def test_matcher_keeps_brothers_apart():
    from fussballdb.ingest.absences import PlayerMatcher

    m = PlayerMatcher.__new__(PlayerMatcher)
    m.by_team = {1: [(10, "said el mala"), (11, "silas")]}
    assert m.match(1, "Said El Mala") == 10
    assert m.match(1, "Malek El Mala") is None  # gleicher Nachname, anderer Vorname
    assert m.match(1, "S. El Mala") == 10
    assert m.match(1, "Silas") == 11


def test_fotmob_apps_update_start_rate_but_not_rates():
    from fussballdb.features.kickbase_projection import _player_table

    t = pd.Timestamp("2026-10-01", tz="UTC")
    rows = [{"match_id": i, "player_id": 1, "name": "A", "team_id": 1, "position": "MF", "started": True,
             "minutes": 90, "kickoff": t + pd.Timedelta(days=7 * i), "xg": 0.5, "xa": 0.0, "goals": 0, "assists": 0,
             "yellow_cards": 0, "src": "understat"} for i in range(3)]
    # Understat fehlt ab Spiel 3: laut FotMob nur noch eingewechselt
    rows += [{"match_id": 3 + i, "player_id": 1, "name": None, "team_id": 1, "position": "Sub", "started": False,
              "minutes": 15, "kickoff": t + pd.Timedelta(days=7 * (3 + i)), "src": "fotmob"} for i in range(2)]
    out = _player_table(pd.DataFrame(rows)).loc[1]
    assert out["p_start"] == 3 / 5 and out["p_sub"] == 2 / 5 and out["sub_minutes"] == 15
    assert out["minutes"] == 270 and out["xg"] == 1.5 and out["name"] == "A"


def test_squad_points_summary():
    from fussballdb.features.kickbase_squad import summarize

    rows = [
        {"kb_id": 1, "name": "A", "position": 4, "team_name": "X", "lineup_pos": 9, "matchday": d, "points": p,
         "minutes": m, "kickoff": None, "gegner": "Y", "heim": True, "saison": "2026/2027"}
        for d, p, m in [(1, 100, 90), (2, 0, 0), (3, 200, 80)]
    ] + [{"kb_id": 2, "name": "B", "position": 1, "team_name": "X", "lineup_pos": None, "matchday": None,
          "points": None, "minutes": None, "kickoff": None, "gegner": None, "heim": None, "saison": None}]
    out = summarize(pd.DataFrame(rows))
    a, b = out["spieler"][1], out["spieler"][0]  # Torwart zuerst
    assert b["name"] == "B" and b["punkte"] == 0 and b["schnitt"] is None and not b["aufgestellt"]
    assert a["punkte"] == 300 and a["einsaetze"] == 2 and a["schnitt"] == 150  # Spiel ohne Minuten zählt nicht
    assert out["spieltage"] == [1, 2, 3] and out["summe"]["je_spieltag"] == {"1": 100, "2": 0, "3": 200}
    assert out["saison"] == "2026/2027" and out["summe"]["schnitt_je_spieler"] == 150

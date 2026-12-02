"""Kickbase-Aufstellung: die Elf mit den meisten erwarteten Punkten am nächsten Spieltag aus dem eigenen
Kader, über alle in Kickbase erlaubten Formationen. Ausfälle (verletzt, gesperrt, laut Kickbase nicht fit)
spielen nicht; sie werden extra aufgeführt.

Dazu die aktuell in Kickbase gesetzte Elf (kb_league_entry.lineup_pos) mit ihren erwarteten Punkten, das Budget
und Tauschvorschläge: Käufe vom Transfermarkt, die die beste Elf verbessern, bezahlt aus Budget plus Erlös aus
null, einem oder zwei Verkäufen, auch wenn dafür die Formation wechselt (z. B. Mittelfeldspieler raus, Stürmer
rein, 4-4-2 → 4-3-3). Gerechnet mit dem Verkauf an Kickbase zum Marktwert und dem Angebotspreis auf dem Markt
(Gebote können höher liegen). Bei negativem Budget dazu der Verkauf, der es mit dem kleinsten Punktverlust ausgleicht."""

import pandas as pd
from sqlalchemy import text

from fussballdb.db.session import engine

from fussballdb.features.kickbase_projection import projections

# Kickbase-Formationen (Abwehr, Mittelfeld, Sturm), immer mit einem Torwart
FORMATIONS = [(3, 4, 3), (3, 5, 2), (3, 6, 1), (4, 2, 4), (4, 3, 3), (4, 4, 2), (4, 5, 1), (5, 2, 3), (5, 3, 2), (5, 4, 1)]
ORDER = ["TW", "ABW", "MF", "ST"]


def best_lineup(squad: pd.DataFrame) -> dict:
    """squad: Zeilen der Projektion (position, kb_punkte, ausfall, …) für den eigenen Kader. Reichen die fitten
    Spieler für keine Formation, bleiben Plätze leer (0 Punkte); `fehlt` nennt sie je Position."""
    fit = squad[squad["ausfall"].isna() & squad["kb_punkte"].notna()]
    by_pos = {p: fit[fit["position"] == p].sort_values("kb_punkte", ascending=False) for p in ORDER}
    best = None
    for d, m, s in FORMATIONS:
        need = {"TW": 1, "ABW": d, "MF": m, "ST": s}
        chosen = pd.concat([by_pos[p].head(n) for p, n in need.items()])
        missing = {p: n - len(by_pos[p].head(n)) for p, n in need.items() if len(by_pos[p]) < n}
        total = float(chosen["kb_punkte"].sum())
        key = (total, -sum(missing.values()))
        if best is None or key > best[0]:
            best = (key, f"{d}-{m}-{s}", chosen, missing)
    cols = ["name", "position", "team_name", "kb_punkte", "einsatz", "gegner"]
    missing_players = squad[squad["ausfall"].notna()]
    out = {"formation": None, "elf": [], "bank": [], "punkte": None, "fehlt": {},
           "ausfaelle": [{"name": r.name, "position": r.position, "grund": r.ausfall} for r in missing_players.itertuples()]}
    (total, _), formation, chosen, missing = best
    if chosen.empty:
        out["hinweis"] = "Keine fitten Spieler im Kader."
        return out
    chosen = chosen.assign(_o=chosen["position"].map(ORDER.index)).sort_values(["_o", "kb_punkte"], ascending=[True, False])
    bench = fit[~fit["player_id"].isin(chosen["player_id"])].sort_values("kb_punkte", ascending=False)
    out.update(formation=formation, punkte=round(total), elf=chosen[cols].to_dict("records"),
               bank=bench[cols].to_dict("records"), fehlt=missing)
    if missing:
        names = {"TW": "Torwart", "ABW": "Abwehr", "MF": "Mittelfeld", "ST": "Sturm"}
        out["hinweis"] = ("Zu wenige fitte Spieler für eine volle Elf, leer bleibt: "
                          + ", ".join(f"{n}× {names[p]}" for p, n in missing.items()) + ".")
    return out


def _formation(players: pd.DataFrame) -> str | None:
    n = players["position"].value_counts()
    return f"{n.get('ABW', 0)}-{n.get('MF', 0)}-{n.get('ST', 0)}" if len(players) else None


def current_lineup(squad: pd.DataFrame) -> dict | None:
    """Die in Kickbase gesetzte Elf: Formation, erwartete Punkte (Ausfälle zählen 0) und wer davon ausfällt."""
    if "lineup_pos" not in squad or squad["lineup_pos"].isna().all():
        return None
    elf = squad[squad["lineup_pos"].notna()].sort_values("lineup_pos")
    pts = elf["kb_punkte"].where(elf["ausfall"].isna()).fillna(0)
    return {"formation": _formation(elf), "punkte": round(float(pts.sum())),
            "elf": [{"name": r.name, "position": r.position, "team_name": r.team_name,
                     "kb_punkte": None if pd.isna(r.kb_punkte) else r.kb_punkte,
                     "ausfall": None if pd.isna(r.ausfall) else r.ausfall} for r in elf.itertuples()]}


def budget() -> dict:
    with engine.connect() as conn:
        r = conn.execute(text("SELECT budget, max_players FROM kb_league_info LIMIT 1")).first()
    return {"budget": r.budget, "max_spieler": r.max_players} if r else {"budget": None, "max_spieler": None}


def _fast_points(players: list[tuple[str, float]]) -> float:
    """Punkte der besten Elf aus (Position, Punkte) fitter Spieler, ohne pandas (für die Tauschsuche)."""
    by = {p: sorted((x for q, x in players if q == p), reverse=True) for p in ORDER}
    return max(sum(sum(by[p][:n]) for p, n in (("TW", 1), ("ABW", d), ("MF", m), ("ST", st)))
               for d, m, st in FORMATIONS)


def _fit(df: pd.DataFrame) -> dict[int, tuple[str, float]]:
    ok = df[df["ausfall"].isna() & df["kb_punkte"].notna()]
    return {int(r.player_id): (r.position, float(r.kb_punkte)) for r in ok.itertuples()}


def _sale(r) -> dict:
    return {"id": int(r.player_id), "name": r.name, "position": r.position,
            "wert": None if pd.isna(r.marktwert) else float(r.marktwert)}


def swaps(squad: pd.DataFrame, market: pd.DataFrame, money: float | None, max_players: int | None = None,
          top: int = 8) -> list[dict]:
    """Käufe vom Transfermarkt, die die beste Elf verbessern, bezahlt aus dem aktuellen Budget plus dem Erlös
    aus Verkäufen an Kickbase (Marktwert): ohne Verkauf (wenn Budget und Kaderplatz reichen), mit einem oder mit
    zwei Verkäufen. Je Kaufspieler die Variante mit den meisten Punkten, bei Gleichstand die mit weniger
    Verkäufen und mehr Restbudget. Budget danach nie negativ (ein negatives Budget beim Anpfiff kostet in Kickbase
    alle Punkte des Spieltags); auch Formationswechsel zählen."""
    from itertools import combinations

    fit = _fit(squad)
    base_pts = _fast_points(list(fit.values()))
    base_form = best_lineup(squad)["formation"]
    buys = market[market["ausfall"].isna() & (market["einsatz"] >= 0.5) & market["kb_punkte"].notna()
                  & market["markt_preis"].notna()]
    rows = list(squad.itertuples())
    value = {int(r.player_id): (0.0 if pd.isna(r.marktwert) else float(r.marktwert)) for r in rows}
    sell_sets = [()] + [(r,) for r in rows] + list(combinations(rows, 2))
    best: dict[int, tuple] = {}
    for b in buys.itertuples():
        bid = int(b.player_id)
        for sold in sell_sets:
            if max_players and len(squad) - len(sold) + 1 > max_players:
                continue
            ids = {int(r.player_id) for r in sold}
            left = None if money is None else money + sum(value[i] for i in ids) - float(b.markt_preis)
            if left is not None and left < 0:
                continue
            gain = _fast_points([v for i, v in fit.items() if i not in ids] + [(b.position, float(b.kb_punkte))]) - base_pts
            if gain <= 0.5:
                continue
            key = (round(gain, 1), -len(sold), left or 0.0)
            if bid not in best or key > best[bid][0]:
                best[bid] = (key, sold, b, left)
    out = []
    for (key, sold, b, left) in sorted(best.values(), key=lambda x: x[0], reverse=True)[:top]:
        ids = {int(r.player_id) for r in sold}
        after = best_lineup(pd.concat([squad[~squad["player_id"].isin(ids)], buys[buys["player_id"] == b.player_id]]))
        out.append({"verkaeufe": [_sale(r) for r in sold], "kauf_id": int(b.player_id), "kauf": b.name,
                    "kauf_position": b.position, "kauf_team": b.team_name, "kauf_preis": float(b.markt_preis),
                    "kauf_punkte": float(b.kb_punkte),
                    "kauf_verkaeufer": getattr(b, "markt_verkaeufer", None) if isinstance(getattr(b, "markt_verkaeufer", None), str) else None,
                    "mehr_punkte": key[0], "formation_vorher": base_form, "formation_nachher": after["formation"],
                    "budget_danach": left})
    return out


def balance(squad: pd.DataFrame, money: float | None) -> dict | None:
    """Budget negativ: welche ein oder zwei Verkäufe an Kickbase es mit dem kleinsten Punktverlust der besten
    Elf wieder auf mindestens 0 bringen."""
    from itertools import combinations

    if money is None or money >= 0:
        return None
    fit = _fit(squad)
    base = _fast_points(list(fit.values()))
    rows = list(squad.itertuples())
    best = None
    for sold in [(r,) for r in rows] + list(combinations(rows, 2)):
        ids = {int(r.player_id) for r in sold}
        left = money + sum(0.0 if pd.isna(r.marktwert) else float(r.marktwert) for r in sold)
        if left < 0:
            continue
        loss = base - _fast_points([v for i, v in fit.items() if i not in ids])
        key = (round(loss, 1), len(sold), -left)
        if best is None or key < best[0]:
            best = (key, sold, left)
    if best is None:
        return {"verkaeufe": [], "weniger_punkte": None, "budget_danach": None,
                "hinweis": "Mit zwei Verkäufen nicht auszugleichen."}
    (loss, _, _), sold, left = best
    return {"verkaeufe": [_sale(r) for r in sold], "weniger_punkte": loss, "budget_danach": left}


def lineup() -> dict:
    df = projections(1)
    if df.empty:
        return {"formation": None, "elf": [], "bank": [], "ausfaelle": [], "hinweis": "Keine offenen Spiele."}
    squad = df[df["im_kader"]]
    if squad.empty:
        return {"formation": None, "elf": [], "bank": [], "ausfaelle": [],
                "hinweis": "Kein eigener Kader geladen (uv run fussballdb kickbase-login, dann fussballdb kickbase)."}
    out = best_lineup(squad)
    money = budget()
    market = df[df["markt_preis"].notna() & ~df["im_kader"]]
    out.update(aktuell=current_lineup(squad), **money,
               tausch=swaps(squad, market, money["budget"], money["max_spieler"]),
               ausgleich=balance(squad, money["budget"]))
    return out

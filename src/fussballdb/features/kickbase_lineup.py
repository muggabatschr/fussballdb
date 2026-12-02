"""Kickbase-Aufstellung: die Elf mit den meisten erwarteten Punkten am nächsten Spieltag aus dem eigenen
Kader, über alle in Kickbase erlaubten Formationen. Ausfälle (verletzt, gesperrt, laut Kickbase nicht fit)
spielen nicht; sie werden extra aufgeführt. Ein leerer Platz kostet in Kickbase 100 Punkte, deshalb füllt ein
ausfallender Spieler eine Lücke (0 Punkte), wenn die fitten nicht reichen, und kein Vorschlag lässt einen Platz
leer.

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


EMPTY_SLOT = -100  # Kickbase: je leerem Platz in der Aufstellung 100 Minuspunkte
NAMES = {"TW": "Torwart", "ABW": "Abwehr", "MF": "Mittelfeld", "ST": "Sturm"}


def best_lineup(squad: pd.DataFrame) -> dict:
    """squad: Zeilen der Projektion (position, kb_punkte, ausfall, …) für den eigenen Kader. Je Formation die
    besten fitten Spieler; reichen sie nicht, füllt ein ausfallender Spieler der Position den Platz (0 Punkte,
    aber kein Abzug, `lueckenfueller`). Erst wenn auch das nicht reicht, bleibt ein Platz leer: −100 Punkte
    (`fehlt`). `punkte` enthält den Abzug; gewählt wird die Formation mit den meisten Punkten."""
    fit = squad[squad["ausfall"].isna() & squad["kb_punkte"].notna()]
    unfit = squad[~squad["player_id"].isin(fit["player_id"])]
    by_pos = {p: fit[fit["position"] == p].sort_values("kb_punkte", ascending=False) for p in ORDER}
    spare = {p: unfit[unfit["position"] == p] for p in ORDER}
    best = None
    for d, m, s in FORMATIONS:
        need = {"TW": 1, "ABW": d, "MF": m, "ST": s}
        chosen = pd.concat([by_pos[p].head(n) for p, n in need.items()])
        gaps = {p: n - len(by_pos[p].head(n)) for p, n in need.items() if len(by_pos[p]) < n}
        fillers = pd.concat([spare[p].head(n) for p, n in gaps.items()]) if gaps else unfit.head(0)
        empty = {p: n - len(spare[p].head(n)) for p, n in gaps.items() if len(spare[p]) < n}
        total = float(chosen["kb_punkte"].sum()) + EMPTY_SLOT * sum(empty.values())
        key = (total, -sum(empty.values()), -len(fillers))
        if best is None or key > best[0]:
            best = (key, f"{d}-{m}-{s}", chosen, fillers, empty)
    cols = ["name", "position", "team_name", "kb_punkte", "einsatz", "gegner"]
    out = {"formation": None, "elf": [], "bank": [], "punkte": None, "fehlt": {},
           "ausfaelle": [{"name": r.name, "position": r.position, "grund": r.ausfall}
                         for r in squad[squad["ausfall"].notna()].itertuples()]}
    (total, _, _), formation, chosen, fillers, empty = best
    if chosen.empty and fillers.empty:
        out["hinweis"] = "Keine Spieler im Kader."
        return out
    elf = pd.concat([chosen.assign(lueckenfueller=False),
                     fillers.assign(kb_punkte=0.0, lueckenfueller=True)])
    elf = elf.assign(_o=elf["position"].map(ORDER.index)).sort_values(["_o", "kb_punkte"], ascending=[True, False])
    bench = fit[~fit["player_id"].isin(chosen["player_id"])].sort_values("kb_punkte", ascending=False)
    out.update(formation=formation, punkte=round(total), elf=elf[cols + ["lueckenfueller"]].to_dict("records"),
               bank=bench[cols].to_dict("records"), fehlt=empty)
    notes = []
    if len(fillers):
        notes.append("Zu wenige fitte Spieler: " + ", ".join(fillers["name"]) + " füll"
                     + ("t" if len(fillers) == 1 else "en") + " trotz Ausfall die Lücke (0 Punkte statt −100).")
    if empty:
        notes.append("Leer bleibt: " + ", ".join(f"{n}× {NAMES[p]}" for p, n in empty.items())
                     + f", je Platz {EMPTY_SLOT} Punkte. Einen Spieler dieser Position kaufen.")
    if notes:
        out["hinweis"] = " ".join(notes)
    return out


def _formation(players: pd.DataFrame) -> str | None:
    n = players["position"].value_counts()
    return f"{n.get('ABW', 0)}-{n.get('MF', 0)}-{n.get('ST', 0)}" if len(players) else None


def current_lineup(squad: pd.DataFrame) -> dict | None:
    """Die in Kickbase gesetzte Elf: Formation, erwartete Punkte (Ausfälle zählen 0, leere Plätze −100) und wer
    davon ausfällt."""
    if "lineup_pos" not in squad or squad["lineup_pos"].isna().all():
        return None
    elf = squad[squad["lineup_pos"].notna()].sort_values("lineup_pos")
    pts = elf["kb_punkte"].where(elf["ausfall"].isna()).fillna(0)
    empty = max(0, 11 - len(elf))
    return {"formation": _formation(elf), "punkte": round(float(pts.sum()) + EMPTY_SLOT * empty), "leer": empty,
            "elf": [{"name": r.name, "position": r.position, "team_name": r.team_name,
                     "kb_punkte": None if pd.isna(r.kb_punkte) else r.kb_punkte,
                     "ausfall": None if pd.isna(r.ausfall) else r.ausfall} for r in elf.itertuples()]}


def budget() -> dict:
    with engine.connect() as conn:
        r = conn.execute(text("SELECT budget, max_players FROM kb_league_info LIMIT 1")).first()
    return {"budget": r.budget, "max_spieler": r.max_players} if r else {"budget": None, "max_spieler": None}


def _fast_points(players: list[tuple[str, float | None]]) -> tuple[float, int]:
    """Punkte der besten Elf und Zahl leerer Plätze aus (Position, Punkte); Punkte None = fällt aus (füllt nur
    eine Lücke mit 0 Punkten). Wie best_lineup, ohne pandas (für die Tauschsuche)."""
    by = {p: sorted((x for q, x in players if q == p and x is not None), reverse=True) for p in ORDER}
    spare = {p: sum(1 for q, x in players if q == p and x is None) for p in ORDER}
    best = None
    for d, m, st in FORMATIONS:
        total, empty = 0.0, 0
        for p, n in (("TW", 1), ("ABW", d), ("MF", m), ("ST", st)):
            total += sum(by[p][:n])
            empty += max(0, n - len(by[p]) - spare[p])
        total += EMPTY_SLOT * empty
        if best is None or (total, -empty) > (best[0], -best[1]):
            best = (total, empty)
    return best


def _all(df: pd.DataFrame) -> dict[int, tuple[str, float | None]]:
    """Alle Spieler: (Position, Punkte), Punkte None bei Ausfall."""
    return {int(r.player_id): (r.position, None if (isinstance(r.ausfall, str) or pd.isna(r.kb_punkte))
                               else float(r.kb_punkte)) for r in df.itertuples()}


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

    allp = _all(squad)
    base_pts, base_empty = _fast_points(list(allp.values()))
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
            pts, empty = _fast_points([v for i, v in allp.items() if i not in ids] + [(b.position, float(b.kb_punkte))])
            # immer eine volle Elf: kein leerer Platz danach, außer es war vorher schon schlimmer
            if empty and empty >= base_empty:
                continue
            gain = pts - base_pts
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
    allp = _all(squad)
    base, base_empty = _fast_points(list(allp.values()))
    rows = list(squad.itertuples())
    best = None
    for sold in [(r,) for r in rows] + list(combinations(rows, 2)):
        ids = {int(r.player_id) for r in sold}
        left = money + sum(0.0 if pd.isna(r.marktwert) else float(r.marktwert) for r in sold)
        if left < 0:
            continue
        pts, empty = _fast_points([v for i, v in allp.items() if i not in ids])
        if empty > base_empty:  # Verkauf darf keine Lücke in die Elf reißen
            continue
        loss = base - pts
        key = (round(loss, 1), len(sold), -left)
        if best is None or key < best[0]:
            best = (key, sold, left)
    if best is None:
        return {"verkaeufe": [], "weniger_punkte": None, "budget_danach": None,
                "hinweis": "Mit zwei Verkäufen nicht auszugleichen, ohne eine Lücke in die Elf zu reißen."}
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

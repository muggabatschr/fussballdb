"""Kickbase-Punkte des eigenen Kaders in der laufenden Saison: je Spieler und Spieltag, gesamt und im Schnitt.

Grundlage sind die Bundesliga-Punkte je Spiel aus der Kickbase-Performance-Historie (kb_points). Gezählt wird die
ganze Saison des Spielers, auch Spieltage vor dem Kauf: wann ein Spieler gekauft wurde, liefert der Import nicht.
Der Schnitt teilt durch die Einsätze (Spiele mit Spielminuten), wie in der Kickbase-App.
"""

from __future__ import annotations

import pandas as pd
from sqlalchemy import text

from fussballdb.db.session import engine

POSITION = {1: "TW", 2: "ABW", 3: "MF", 4: "ST"}
ORDER = {"TW": 0, "ABW": 1, "MF": 2, "ST": 3}

SQL = text(
    """
    WITH season AS (
        SELECT season FROM kb_points WHERE season LIKE '%/%' ORDER BY kickoff DESC LIMIT 1
    )
    SELECT p.kb_id, trim(coalesce(p.first_name, '') || ' ' || p.last_name) AS name, p.position, t.name AS team_name,
           e.lineup_pos, k.matchday, k.points, k.minutes, k.kickoff,
           CASE WHEN m.home_team_id = p.team_id THEN ta.name ELSE th.name END AS gegner,
           m.home_team_id = p.team_id AS heim, (SELECT season FROM season) AS saison
    FROM kb_league_entry e
    JOIN kb_player p ON p.kb_id = e.kb_id
    LEFT JOIN team t ON t.id = p.team_id
    LEFT JOIN kb_points k ON k.kb_id = p.kb_id AND k.season = (SELECT season FROM season)
    LEFT JOIN match m ON m.id = k.match_id
    LEFT JOIN team th ON th.id = m.home_team_id
    LEFT JOIN team ta ON ta.id = m.away_team_id
    WHERE e.kind = 'kader'
    """
)


def summarize(df: pd.DataFrame) -> dict:
    """Je Spieler: Einsätze, Punkte gesamt, Schnitt je Einsatz, Schnitt der letzten fünf Einsätze und die Punkte je
    Spieltag; dazu die Summe des Kaders je Spieltag. df: eine Zeile je Spieler und Spiel (ohne Spiel: matchday NaN)."""
    games = df[df["matchday"].notna()].copy()
    games["matchday"] = games["matchday"].astype(int)
    players = []
    for kb_id, g in df.groupby("kb_id", sort=False):
        first = g.iloc[0]
        played = games[(games["kb_id"] == kb_id)].sort_values("matchday")
        used = played[played["minutes"] > 0]
        total = int(played["points"].sum())
        players.append({
            "kb_id": int(kb_id), "name": first["name"], "position": POSITION.get(int(first["position"]), "MF"),
            "team_name": first["team_name"], "aufgestellt": pd.notna(first["lineup_pos"]),
            "einsaetze": len(used), "punkte": total,
            "schnitt": round(total / len(used), 1) if len(used) else None,
            "schnitt_letzte5": round(float(used["points"].tail(5).mean()), 1) if len(used) else None,
            "spiele": {str(r.matchday): {"punkte": int(r.points), "minuten": int(r.minutes), "gegner": r.gegner,
                                         "heim": bool(r.heim) if pd.notna(r.heim) else None}
                       for r in played.itertuples()},
        })
    players.sort(key=lambda p: (ORDER[p["position"]], -p["punkte"]))
    days = sorted(games["matchday"].unique().tolist())
    per_day = games.groupby("matchday")["points"].sum()
    total = sum(p["punkte"] for p in players)
    return {
        "saison": df["saison"].dropna().iloc[0] if df["saison"].notna().any() else None,
        "spieltage": days,
        "spieler": players,
        "summe": {
            "punkte": total,
            "schnitt_je_spieler": round(total / len(players), 1) if players else None,
            "je_spieltag": {str(d): int(per_day[d]) for d in days},
        },
        "hinweis": "Punkte der ganzen Saison je Spieler, auch vor dem Kauf (Kaufdatum liefert Kickbase dem Import "
                   "nicht). Schnitt je Einsatz mit Spielminuten.",
    }


def squad_points() -> dict:
    """Saisonpunkte des aktuellen Kickbase-Kaders; leerer Kader, wenn nicht angemeldet."""
    df = pd.read_sql(SQL, engine)
    if df.empty:
        return {"saison": None, "spieltage": [], "spieler": [], "summe": {"punkte": 0, "schnitt_je_spieler": None,
                                                                          "je_spieltag": {}}, "hinweis": ""}
    return summarize(df)

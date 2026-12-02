"""Erwartete Ereignisse je Spieler für die nächsten Spieltage (Grundlage für Kickbase).

Pro Spieler und Spiel: Einsatzchance, erwartete Minuten, Tore, Vorlagen, Zu-null-Chance (Torwart und
Abwehr) und Kartenrisiko. Die Torerwartung des Teams gegen den jeweiligen Gegner kommt aus der
gespeicherten Live-Prognose, die Spielerraten aus xG/xA der letzten Monate (geglättet zum
Positionsschnitt). Eine Kickbase-Punktzahl wird erst berechnet, wenn echte Kickbase-Punkte zum
Kalibrieren vorliegen."""

from math import exp

import json

import numpy as np
import pandas as pd
from sqlalchemy import text

from fussballdb.config import DEFAULT_SEASONS
from fussballdb.db.session import engine
from fussballdb.features.lineup_strength import _norm
from fussballdb.ingest import matchpage

POSITION = {"GK": "TW", "DC": "ABW", "DR": "ABW", "DL": "ABW", "DML": "ABW", "DMR": "ABW",
            "DMC": "MF", "MC": "MF", "AMC": "MF", "AML": "MF", "AMR": "MF", "ML": "MF", "MR": "MF",
            "FW": "ST", "FWL": "ST", "FWR": "ST"}
WINDOW_DAYS = 300
FORM_MATCHES = 5  # Startelf-Quote aus den letzten 5 Spielen des Teams
PRIOR_MINUTES = 900.0  # Glättung der Raten pro 90 Minuten zum Positionsschnitt

APPS_SQL = text(
    """
    SELECT pm.match_id, pm.player_id, p.name, pm.team_id, pm.position, pm.started, pm.minutes,
           pm.xg, pm.xa, pm.goals, pm.assists, pm.yellow_cards, pm.red_cards, m.kickoff
    FROM player_match pm JOIN match m ON m.id = pm.match_id JOIN player p ON p.id = pm.player_id
    WHERE m.kickoff > now() - make_interval(days => :days)
    """
)
FIXTURES_SQL = text(
    """
    SELECT m.id AS match_id, m.matchday, m.kickoff, m.home_team_id, m.away_team_id,
           ht.name AS home, at.name AS away, p.exp_home_goals, p.exp_away_goals, p.p_home, p.p_draw, p.p_away
    FROM match m JOIN season s ON s.id = m.season_id
    JOIN team ht ON ht.id = m.home_team_id JOIN team at ON at.id = m.away_team_id
    LEFT JOIN prediction p ON p.match_id = m.id AND p.basis = 'live' AND p.model_version NOT LIKE 'alt-%'
    WHERE s.start_year = :y AND NOT m.finished
    ORDER BY m.kickoff
    """
)
# Spiele mit FotMob-Aufstellung, aber ohne Understat-Einsätze (Understat-Ausfall ab dem 31.10.2026)
FOTMOB_GAP_SQL = text(
    """
    SELECT p.match_id, m.kickoff, m.home_team_id, m.away_team_id, p.lineup
    FROM match_page p JOIN match m ON m.id = p.match_id
    WHERE p.competition = 'BL' AND m.finished AND p.lineup IS NOT NULL AND p.lineup_type <> 'predicted'
      AND m.kickoff > now() - make_interval(days => :days)
      AND NOT EXISTS (SELECT 1 FROM player_match pm WHERE pm.match_id = m.id)
    """
)
ABSENT_SQL = text("SELECT player_id, kind FROM player_absence WHERE active AND player_id IS NOT NULL")
TEAM_XG_SQL = text(
    """
    SELECT x.team_id, avg(x.xg) AS xg, avg(o.xg) AS xga
    FROM match_team_stats x JOIN match_team_stats o ON o.match_id = x.match_id AND o.team_id <> x.team_id
    JOIN match m ON m.id = x.match_id
    WHERE m.finished AND m.kickoff > now() - make_interval(days => :days)
    GROUP BY x.team_id
    """
)
KB_SQL = text(
    """
    SELECT k.kb_id, k.player_id, k.position AS kb_position, k.status AS kb_status, k.market_value, k.mv_trend, k.avg_points, k.total_points,
           (SELECT v.value FROM kb_market_value v WHERE v.kb_id = k.kb_id AND v.day <= current_date - 7
            ORDER BY v.day DESC LIMIT 1) AS mv_7d,
           mk.price AS markt_preis, mk.seller AS markt_verkaeufer, mk.listed_at AS markt_seit,
           mk.expires_at AS markt_ablauf, mk.offers AS markt_gebote, mk.fetched_at AS markt_stand,
           EXISTS (SELECT 1 FROM kb_league_entry e WHERE e.kb_id = k.kb_id AND e.kind = 'kader') AS im_kader,
           (SELECT e.lineup_pos FROM kb_league_entry e WHERE e.kb_id = k.kb_id AND e.kind = 'kader' LIMIT 1) AS lineup_pos
    FROM kb_player k
    -- abgelaufene Kickbase-Angebote zählen nicht mehr, auch wenn der letzte Abruf älter ist
    LEFT JOIN LATERAL (SELECT * FROM kb_league_entry e WHERE e.kb_id = k.kb_id AND e.kind = 'markt'
                       AND (e.expires_at IS NULL OR e.expires_at > now()) LIMIT 1) mk ON true
    WHERE k.player_id IS NOT NULL
    """
)
KB_POSITION = {1: "TW", 2: "ABW", 3: "MF", 4: "ST"}  # kb_player.position
# Kickbase-Status: 0 fit, 1 verletzt, 2 angeschlagen, 4 Aufbautraining -> Faktor auf die Einsatzchance
KB_STATUS_FACTOR = {0: 1.0, 1: 0.0, 2: 0.6, 4: 0.3}

LINEUP_SQL = text(
    """
    SELECT DISTINCT ON (l.match_id, l.player_id) l.match_id, l.player_id, l.role
    FROM lineup_snapshot l WHERE l.status = 'vorschau' AND l.player_id IS NOT NULL
    ORDER BY l.match_id, l.player_id, l.fetched_at DESC
    """
)


def _fotmob_role(fm: dict | None, name: str) -> str | None:
    """Rolle laut FotMob-Aufstellung. Offiziell: "elf", "bank", "fehlt"; voraussichtlich: "elf?", "nicht_elf?".
    None ohne FotMob-Aufstellung."""
    if not fm:
        return None
    n = _norm(name)
    keys = {n, "_last:" + n.split(" ")[-1]} if n else set()
    if fm["offiziell"]:
        return "elf" if keys & fm["startelf"] else "bank" if keys & fm["bank"] else "fehlt"
    return "elf?" if keys & fm["startelf"] else "nicht_elf?"


# (Ligainsider, FotMob voraussichtlich) -> (Chance Startelf, Chance Einwechslung)
START_TABLE = {
    ("start", "elf?"): (0.92, 0.05), ("start", "nicht_elf?"): (0.6, 0.25), ("start", None): (0.9, 0.05),
    ("alternative", "elf?"): (0.6, 0.25), ("alternative", "nicht_elf?"): (0.15, 0.45), ("alternative", None): (0.35, 0.4),
    ("bank", "elf?"): (0.4, 0.4), ("bank", "nicht_elf?"): (0.03, 0.5), ("bank", None): (0.05, 0.5),
}


def start_chance(ligainsider: str | None, fotmob: str | None, p_start: float, p_sub: float) -> tuple[float, float]:
    """Chance auf Startelf und Einwechslung aus Ligainsider (start, alternative, bank), FotMob und der
    Startelf-Quote der letzten Spiele. Die offizielle FotMob-Aufstellung (etwa eine Stunde vor dem Anpfiff) gilt
    allein; vorher zählen Ligainsider und die voraussichtliche FotMob-Elf zusammen."""
    if fotmob == "elf":
        return 0.98, 0.0
    if fotmob == "bank":
        return 0.0, max(p_sub, 0.3)
    if fotmob == "fehlt":
        return 0.0, 0.0
    if (ligainsider, fotmob) in START_TABLE:
        return START_TABLE[(ligainsider, fotmob)]
    if fotmob == "elf?":
        return max(0.75, p_start), min(p_sub, 0.1)
    if fotmob == "nicht_elf?":
        return p_start * 0.4, p_sub
    return p_start, p_sub


def _fotmob_apps(apps: pd.DataFrame) -> pd.DataFrame:
    """Einsätze aus der FotMob-Aufstellung für Spiele, die bei Understat fehlen: Startelf und Minuten (aus Aus- und
    Einwechslung), ohne xG. Sonst bliebe die Startelf-Quote auf dem Stand vor der Lücke stehen (Tanaka: bis Ende
    Oktober Stammspieler, danach eingewechselt, trotzdem mit 100 % Startelf gerechnet). Zuordnung über den
    vollen Namen, sonst den eindeutigen Nachnamen unter den Spielern des Teams."""

    with engine.connect() as conn:
        games = conn.execute(FOTMOB_GAP_SQL, {"days": WINDOW_DAYS}).all()
    if not games:
        return apps.head(0)
    full: dict[tuple[int, str], int] = {}
    last: dict[tuple[int, str], set[int]] = {}
    for r in apps[["player_id", "name", "team_id"]].drop_duplicates().itertuples():
        n = _norm(r.name)
        full[(r.team_id, n)] = r.player_id
        last.setdefault((r.team_id, n.split()[-1] if n else ""), set()).add(r.player_id)
    rows = []
    for g in games:
        lineup = json.loads(g.lineup)
        for side, team in (("home", g.home_team_id), ("away", g.away_team_id)):
            t = lineup.get(side) or {}
            for started, group in ((True, t.get("startelf") or []), (False, t.get("bank") or [])):
                for p in group:
                    if started:
                        minutes = min(90, p["raus"]) if p.get("raus") else 90
                    else:
                        minutes = max(1, 90 - p["rein"]) if p.get("rein") else 0
                    if not minutes:
                        continue
                    n = _norm(p.get("voller_name") or p.get("name") or "")
                    pid = full.get((team, n))
                    if pid is None:
                        cand = last.get((team, _norm(p.get("name") or "").split()[-1] if p.get("name") else ""), set())
                        pid = next(iter(cand)) if len(cand) == 1 else None
                    if pid is None:
                        continue
                    rows.append({"match_id": g.match_id, "player_id": pid, "name": None, "team_id": team,
                                 "position": "Sub", "started": started, "minutes": minutes, "kickoff": g.kickoff,
                                 "src": "fotmob"})
    out = pd.DataFrame(rows)
    if not out.empty:
        out["kickoff"] = pd.to_datetime(out["kickoff"], utc=True)
    return out


def _player_table(apps: pd.DataFrame) -> pd.DataFrame:
    """Raten pro 90 Minuten je Spieler (letzter Verein), Position, Startelf-Quote."""
    # src "fotmob": nur Startelf und Minuten (Spiele ohne Understat), zählt für Verein und Startelf-Quote, nicht
    # für die Raten pro 90 Minuten
    if "src" not in apps:
        apps = apps.assign(src="understat")
    apps = apps.sort_values("kickoff")
    last_team = apps.groupby("player_id")["team_id"].last()
    apps = apps[apps["team_id"] == apps["player_id"].map(last_team)]
    rated = apps[apps["src"] == "understat"]
    played = rated[rated["position"] != "Sub"]
    pos = played.groupby("player_id")["position"].agg(lambda s: s.mode().iat[0]).map(POSITION).fillna("MF")
    agg = rated.groupby("player_id").agg(name=("name", "last"), team_id=("team_id", "last"), minutes=("minutes", "sum"),
                                        xg=("xg", "sum"), xa=("xa", "sum"), goals=("goals", "sum"),
                                        assists=("assists", "sum"), yellow=("yellow_cards", "sum"),
                                        apps=("match_id", "nunique"))
    agg["position"] = pos.reindex(agg.index).fillna("MF")
    # Startelf-Quote und Einwechsel-Minuten aus den letzten Spielen des Teams
    team_matches = apps.groupby("team_id")["match_id"].apply(lambda s: list(dict.fromkeys(s))[-FORM_MATCHES:])
    starts, sub_min = {}, {}
    for pid, row in agg.iterrows():
        recent = team_matches.get(row["team_id"], [])
        mine = apps[(apps["player_id"] == pid) & apps["match_id"].isin(recent)]
        starts[pid] = mine["started"].sum() / max(len(recent), 1)
        subs = mine[~mine["started"]]
        sub_min[pid] = (subs["minutes"].mean() if len(subs) else 20.0, len(subs) / max(len(recent), 1))
    agg["p_start"] = pd.Series(starts)
    agg["sub_minutes"] = pd.Series({k: v[0] for k, v in sub_min.items()})
    agg["p_sub"] = pd.Series({k: v[1] for k, v in sub_min.items()})
    # Raten pro 90, geglättet zum Positionsschnitt
    for col in ("xg", "xa", "yellow"):
        pos_rate = agg.groupby("position").apply(lambda g: g[col].sum() / max(g["minutes"].sum(), 1))
        prior = agg["position"].map(pos_rate)
        agg[f"{col}90"] = (agg[col] + prior * PRIOR_MINUTES) / (agg["minutes"] + PRIOR_MINUTES) * 90
    return agg


def projections(matchdays: int = 1) -> pd.DataFrame:
    df = match_rows(matchdays)
    if df.empty:
        return df
    return _aggregate(df)


def match_rows(matchdays: int = 1) -> pd.DataFrame:
    """Erwartete Ereignisse je Spieler und Spiel der nächsten `matchdays` Spieltage (vor der Summierung).
    Grundlage für Kickbase und die Torschützen-Prognose (features/scorers.py)."""
    apps = pd.read_sql(APPS_SQL, engine, params={"days": WINDOW_DAYS})
    apps["kickoff"] = pd.to_datetime(apps["kickoff"], utc=True)
    fixtures = pd.read_sql(FIXTURES_SQL, engine, params={"y": max(DEFAULT_SEASONS)})
    if fixtures.empty:
        return pd.DataFrame()
    first = fixtures["matchday"].min()
    fixtures = fixtures[fixtures["matchday"] < first + matchdays]
    team_xg = pd.read_sql(TEAM_XG_SQL, engine, params={"days": WINDOW_DAYS}).set_index("team_id")
    absent = pd.read_sql(ABSENT_SQL, engine)
    absent = dict(zip(absent["player_id"], absent["kind"]))
    kb = pd.read_sql(KB_SQL, engine).drop_duplicates("player_id").set_index("player_id")
    lineup = pd.read_sql(LINEUP_SQL, engine)
    lineup = {(r.match_id, r.player_id): r.role for r in lineup.itertuples()}
    fotmob = matchpage.lineup_names(fixtures["match_id"].tolist())
    players = _player_table(pd.concat([apps.assign(src="understat"), _fotmob_apps(apps)], ignore_index=True))
    # Für Kickbase zählt die Kickbase-Position (Aufstellung, Zu-null-Punkte), nicht die Spielposition laut
    # Understat: z. B. Conté spielt dort meist im Mittelfeld, Kickbase führt ihn als Stürmer
    kb_pos = kb["kb_position"].map(KB_POSITION).dropna()
    players["position"] = kb_pos.reindex(players.index).fillna(players["position"])

    rows = []
    for f in fixtures.itertuples():
        for team, opp, own_goals, opp_goals in ((f.home_team_id, f.away, f.exp_home_goals, f.exp_away_goals),
                                                (f.away_team_id, f.home, f.exp_away_goals, f.exp_home_goals)):
            if pd.isna(own_goals):
                continue
            base = team_xg.loc[team] if team in team_xg.index else None
            scale = own_goals / base["xg"] if base is not None and base["xg"] > 0 else 1.0
            p_clean = exp(-opp_goals)  # Poisson: Gegner trifft nicht
            home_side = team == f.home_team_id
            p_win = f.p_home if home_side else f.p_away
            p_draw = f.p_draw
            team_name = f.home if team == f.home_team_id else f.away
            for pid, p in players[players["team_id"] == team].iterrows():
                status = absent.get(pid)
                role = lineup.get((f.match_id, pid))
                fm = _fotmob_role(fotmob.get((f.match_id, team == f.home_team_id)), p["name"])
                if status:
                    p_start = p_sub = 0.0
                else:
                    p_start, p_sub = start_chance(role, fm, float(p["p_start"]), float(p["p_sub"]))
                kbp = kb.loc[pid] if pid in kb.index else None
                if kbp is not None and not status:
                    factor = KB_STATUS_FACTOR.get(int(kbp["kb_status"] or 0), 1.0)
                    p_start, p_sub = p_start * factor, p_sub * factor
                    if factor == 0:
                        status = "injury"
                minutes = p_start * 85 + p_sub * float(p["sub_minutes"])
                share = minutes / 90
                rows.append({
                    "match_id": int(f.match_id),
                    "player_id": int(pid), "name": p["name"], "team_id": int(team), "team_name": team_name,
                    "position": p["position"],
                    "matchday": int(f.matchday), "kickoff": f.kickoff, "gegner": opp, "heim": team == f.home_team_id,
                    "ausfall": status, "aufstellung": role, "einsatz": round(p_start, 2), "minuten": round(minutes),
                    "tore": p["xg90"] * share * scale, "vorlagen": p["xa90"] * share * scale,
                    "zu_null": p_clean * min(share, 1.0) if p["position"] in ("TW", "ABW") else None,
                    "gelb": p["yellow90"] * share,
                    "saison_tore": int(p["goals"]), "saison_vorlagen": int(p["assists"]),
                    "kb_id": int(kbp["kb_id"]) if kbp is not None else None,
                    "p_play": min(p_start + p_sub, 1.0), "p_start": p_start,
                    "p_win": (p_win or 0) * min(p_start + p_sub, 1.0), "p_draw": (p_draw or 0) * min(p_start + p_sub, 1.0),
                    "conceded_exp": opp_goals * min(share, 1.0), "clean_exp": p_clean * p_start,
                })
    return pd.DataFrame(rows)


def _aggregate(df: pd.DataFrame) -> pd.DataFrame:
    kb = pd.read_sql(KB_SQL, engine).drop_duplicates("player_id").set_index("player_id")
    df["kb_punkte"] = _expected_kickbase_points(df)
    # über mehrere Spieltage aufsummieren
    agg = df.groupby(["player_id", "name", "team_id", "team_name", "position"], as_index=False).agg(
        spiele=("matchday", "nunique"), einsatz=("einsatz", "mean"), minuten=("minuten", "sum"),
        tore=("tore", "sum"), vorlagen=("vorlagen", "sum"), zu_null=("zu_null", "sum"), gelb=("gelb", "sum"),
        ausfall=("ausfall", "first"), aufstellung=("aufstellung", "first"),
        gegner=("gegner", lambda s: list(s)), heim=("heim", lambda s: list(s)),
        saison_tore=("saison_tore", "first"), saison_vorlagen=("saison_vorlagen", "first"),
        kb_punkte=("kb_punkte", lambda x: x.sum(min_count=1)), kb_id=("kb_id", "first"))
    agg["torbeteiligung"] = agg["tore"] + agg["vorlagen"]
    agg = agg.merge(kb.reset_index()[["player_id", "market_value", "mv_7d", "avg_points", "markt_preis", "markt_ablauf",
                                      "markt_verkaeufer", "markt_seit", "markt_gebote", "markt_stand",
                                      "im_kader", "lineup_pos"]], on="player_id", how="left")
    agg["marktwert"] = agg["market_value"]
    agg["trend_7t"] = (agg["market_value"] / agg["mv_7d"] - 1).where(agg["mv_7d"] > 0)
    agg["punkte_pro_mio"] = (agg["kb_punkte"] / (agg["market_value"] / 1e6)).where(agg["market_value"] > 0)
    agg["im_kader"] = agg["im_kader"].fillna(False).astype(bool)
    agg["aufgestellt"] = agg["lineup_pos"].notna()  # steht in der aktuellen Kickbase-Elf
    agg = agg.drop(columns=["market_value", "mv_7d"])
    return agg.sort_values("kb_punkte", ascending=False).round(
        {"einsatz": 2, "tore": 2, "vorlagen": 2, "zu_null": 2, "gelb": 2, "torbeteiligung": 2, "kb_punkte": 0,
         "trend_7t": 3, "punkte_pro_mio": 1})


_MODEL: dict = {}


def _expected_kickbase_points(df: pd.DataFrame) -> np.ndarray:
    """Erwartete Kickbase-Punkte je Spieler und Spiel aus den erwarteten Ereignissen (Modell aus
    features/kickbase_points.py, eingestellt an allen vorhandenen Kickbase-Punkten)."""
    from fussballdb.features.kickbase_points import KickbasePointsModel, load_training

    data = load_training()
    if data.empty:
        return np.full(len(df), np.nan)
    if _MODEL.get("n") != len(data):
        _MODEL.update(n=len(data), model=KickbasePointsModel().fit(data))
    model = _MODEL["model"]
    feats = pd.DataFrame({
        "kb_id": df["kb_id"], "played": df["p_play"], "started": df["p_start"], "minutes": df["minuten"],
        "goals": df["tore"], "assists": df["vorlagen"], "conceded": df["conceded_exp"],
        "clean_sheet": df["clean_exp"], "win": df["p_win"], "draw": df["p_draw"], "yellow": df["gelb"],
        "red": 0.01 * df["p_play"],
    })
    pos = df["position"]
    pts = model.predict(feats, pos)
    return np.where(df["kb_id"].notna(), pts, np.nan)

"""Zugriff auf die (inoffizielle) Kickbase-API mit dem eigenen Konto.

Das Passwort wird nie gespeichert: Die Anmeldung (Formular im Kickbase-Tab der Web-App oder
`fussballdb kickbase-login` im Terminal) schickt E-Mail und Passwort einmal an Kickbase und legt nur das
zurückgegebene Token in der Tabelle kb_session ab. Alle Importe lesen damit."""

import json
from datetime import datetime, timezone
from pathlib import Path

import httpx
from sqlalchemy import text

from fussballdb.config import CACHE_DIR

API = "https://api.kickbase.com"
TOKEN_FILE: Path = CACHE_DIR / "kickbase.json"  # frühere Ablage, wird beim ersten Lesen übernommen


class KickbaseAuthError(RuntimeError):
    pass


def _store(sess: dict) -> None:
    from fussballdb.db.session import engine

    with engine.begin() as conn:
        conn.execute(text("DELETE FROM kb_session"))
        conn.execute(text("INSERT INTO kb_session (id, token, expires, leagues, league_id, updated_at) "
                          "VALUES (1, :t, :e, :l, :lid, now())"),
                     {"t": sess["token"], "e": sess.get("expires"), "l": json.dumps(sess.get("leagues") or []),
                      "lid": sess.get("league_id")})


def login(email: str, password: str) -> dict:
    resp = httpx.post(f"{API}/v4/user/login", json={"em": email, "pass": password, "loy": False, "rep": {}},
                      headers={"Accept": "application/json"}, timeout=30)
    if resp.status_code != 200:
        raise KickbaseAuthError(f"Anmeldung fehlgeschlagen ({resp.status_code}). E-Mail und Passwort prüfen.")
    data = resp.json()
    token = data.get("tkn") or data.get("token")
    if not token:
        raise KickbaseAuthError("Anmeldung ohne Token beantwortet, die API hat sich vermutlich geändert.")
    leagues = [{"id": str(l.get("id")), "name": l.get("n") or l.get("name")} for l in data.get("srvl", []) or []]
    _store({"token": token, "expires": data.get("tknex"), "leagues": leagues,
            "league_id": leagues[0]["id"] if leagues else None})
    if TOKEN_FILE.exists():
        TOKEN_FILE.unlink()  # alte Datei mit Token nicht liegen lassen
    return {"expires": data.get("tknex"), "leagues": leagues}


def session() -> dict:
    """Gespeicherte Anmeldung: {token, expires, leagues, league_id}."""
    from fussballdb.db.session import engine

    with engine.connect() as conn:
        row = conn.execute(text("SELECT token, expires, leagues, league_id FROM kb_session WHERE id = 1")).first()
    if row is None and TOKEN_FILE.exists():  # frühere Ablage übernehmen
        old = json.loads(TOKEN_FILE.read_text())
        leagues = [{"id": str(l["id"]), "name": l.get("name")} for l in old.get("leagues") or []]
        _store({**old, "leagues": leagues, "league_id": leagues[0]["id"] if leagues else None})
        TOKEN_FILE.unlink()
        return session()
    if row is None:
        raise KickbaseAuthError("Kein Kickbase-Zugang hinterlegt. Im Kickbase-Tab anmelden "
                                "oder `uv run fussballdb kickbase-login` ausführen.")
    return {"token": row[0], "expires": row[1], "leagues": json.loads(row[2] or "[]"), "league_id": row[3]}


def has_session() -> bool:
    try:
        session()
        return True
    except Exception:
        return False


def status() -> dict:
    """Für die Web-App: angemeldet?, gültig bis, Ligen, gewählte Liga. Nie das Token."""
    try:
        s = session()
    except Exception:
        return {"angemeldet": False}
    expired = False
    if s.get("expires"):
        try:
            expired = datetime.fromisoformat(s["expires"].replace("Z", "+00:00")) < datetime.now(timezone.utc)
        except ValueError:
            pass
    last, nxt = league_fetched_at(), next_refresh()
    return {"angemeldet": not expired, "abgelaufen": expired, "gueltig_bis": s.get("expires"),
            "ligen": s.get("leagues") or [], "liga": s.get("league_id"),
            "markt_stand": last.isoformat() if last else None, "naechster_abruf": nxt.isoformat() if nxt else None}


def choose_league(league_id: str) -> None:
    from fussballdb.db.session import engine

    s = session()
    if league_id not in {l["id"] for l in s.get("leagues") or []}:
        raise KickbaseAuthError("Diese Liga gibt es in deinem Konto nicht.")
    with engine.begin() as conn:
        conn.execute(text("UPDATE kb_session SET league_id = :l WHERE id = 1"), {"l": league_id})


def logout() -> None:
    from fussballdb.db.session import engine

    with engine.begin() as conn:
        conn.execute(text("DELETE FROM kb_session"))
    if TOKEN_FILE.exists():
        TOKEN_FILE.unlink()


RETRY_WAIT = (3, 10, 30, 60)  # Sekunden; Kickbase trennt bei Last gelegentlich die Verbindung


def get(path: str, **params):
    """GET auf die Kickbase-API mit dem gespeicherten Token; wiederholt bei Verbindungs- und Serverfehlern."""
    import time

    headers = {"Authorization": f"Bearer {session()['token']}", "Accept": "application/json"}
    for attempt in range(len(RETRY_WAIT) + 1):
        try:
            resp = httpx.get(f"{API}{path}", params=params or None, timeout=60, headers=headers)
        except httpx.TransportError:
            if attempt == len(RETRY_WAIT):
                raise
            time.sleep(RETRY_WAIT[attempt])
            continue
        if resp.status_code in (401, 403):
            raise KickbaseAuthError("Kickbase-Anmeldung abgelaufen oder ungültig. Im Kickbase-Tab neu anmelden "
                                    "oder `uv run fussballdb kickbase-login` ausführen.")
        if (resp.status_code == 429 or resp.status_code >= 500) and attempt < len(RETRY_WAIT):
            time.sleep(RETRY_WAIT[attempt])
            continue
        resp.raise_for_status()
        return resp.json()
    raise AssertionError("unreachable")


# --- Import -----------------------------------------------------------------------------------------

import re
import time
import unicodedata
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

DELAY = 0.35  # Pause zwischen Anfragen (inoffizielle API, sparsam bleiben)
BERLIN = ZoneInfo("Europe/Berlin")


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z]", "", s)


def _team_map(session: Session) -> dict[int, int]:
    """Kickbase-Team-ID -> unsere Team-ID über die Kurznamen der Tabelle ("Bayern", "Gladbach" …)."""
    from fussballdb.ingest.team_mapping import TeamResolver

    resolver = TeamResolver(session)
    out = {}
    for t in get("/v4/competitions/1/table")["it"]:
        team_id = resolver.find(t["tn"])
        if team_id:
            out[int(t["tid"])] = team_id
    return out


def _match_lookup(session: Session) -> dict:
    """(Berliner Datum, Team-ID) -> (match_id, Heimtore, Gasttore), um Kickbase-Spiele zuzuordnen. Früher nur über
    Datum und Ergebnis: das war bei zwei gleichen Ergebnissen am selben Tag mehrdeutig und vor dem Ergebnis-Import
    leer."""
    rows = session.execute(text(
        "SELECT id, (kickoff AT TIME ZONE 'Europe/Berlin')::date, home_team_id, away_team_id, home_goals, away_goals "
        "FROM match")).all()
    out: dict = {}
    for mid, d, h, a, hg, ag in rows:
        out[(d, h)] = out[(d, a)] = (mid, hg, ag)
    return out


def _match_for(matches: dict, day, team_id: int, t1g, t2g) -> int | None:
    """Spiel des aktuellen Vereins an dem Tag; passt das Ergebnis nicht (Spieler damals bei einem anderen Verein),
    keins. Ohne Ergebnis in der Datenbank zählt der Tag allein."""
    hit = matches.get((day, team_id))
    if not hit:
        return None
    mid, hg, ag = hit
    return mid if hg is None or (hg, ag) == (t1g, t2g) else None


def relink_players(session: Session) -> int:
    """Kickbase-Spieler neu den eigenen Spielern zuordnen (ohne Kickbase-Abruf), z. B. nach einer Korrektur am
    Namensabgleich. Liefert die Zahl geänderter Zuordnungen."""
    from fussballdb.ingest.absences import PlayerMatcher

    matcher = PlayerMatcher(session, all_time=True)
    changed = 0
    for kb_id, first, last, team_id, old in session.execute(text(
            "SELECT kb_id, first_name, last_name, team_id, player_id FROM kb_player WHERE team_id IS NOT NULL")).all():
        pid = matcher.match(team_id, f"{first or ''} {last}".strip()) or matcher.match(team_id, last)
        if pid != old:
            session.execute(text("UPDATE kb_player SET player_id = :p WHERE kb_id = :k"), {"p": pid, "k": kb_id})
            changed += 1
    return changed


def link_points(session: Session) -> int:
    """Kickbase-Punkte ohne Spiel nachträglich über Datum und Verein des Spielers zuordnen, nur in der laufenden
    Saison (davor kann der Spieler bei einem anderen Verein gewesen sein)."""
    from fussballdb.maintenance import CURRENT_SEASON

    return session.execute(text("""
        UPDATE kb_points p SET match_id = m.id
        FROM kb_player k, match m JOIN season s ON s.id = m.season_id
        WHERE p.match_id IS NULL AND k.kb_id = p.kb_id AND k.team_id IS NOT NULL AND s.start_year = :season
          AND (m.home_team_id = k.team_id OR m.away_team_id = k.team_id)
          AND (m.kickoff AT TIME ZONE 'Europe/Berlin')::date = (p.kickoff AT TIME ZONE 'Europe/Berlin')::date"""),
        {"season": CURRENT_SEASON}).rowcount


def ingest_players(session: Session, history: bool = True, mv_days: int = 365, progress=None) -> dict:
    """Alle Spieler der 18 Bundesligisten mit Marktwert, Punkte-Historie und Marktwert-Verlauf."""
    from fussballdb.db.models import KbMarketValue, KbPlayer, KbPoints
    from fussballdb.ingest.absences import PlayerMatcher
    from fussballdb.ingest.upsert import upsert

    teams = _team_map(session)
    matcher = PlayerMatcher(session, all_time=True)
    # in den letzten 24 Stunden vollständig geladene Spieler überspringen (Fortsetzen nach Abbruch)
    done_today = set(session.execute(text(
        "SELECT p.kb_id FROM kb_player p WHERE p.updated_at > now() - interval '24 hours' "
        "AND EXISTS (SELECT 1 FROM kb_market_value v WHERE v.kb_id = p.kb_id AND v.day >= current_date - 2)")).scalars())
    matches = _match_lookup(session)
    stats = {"spieler": 0, "zugeordnet": 0, "punkte": 0, "marktwerte": 0}
    for kb_tid, team_id in teams.items():
        roster = get(f"/v4/competitions/1/teams/{kb_tid}/teamprofile")["it"]
        time.sleep(DELAY)
        for p in roster:
            kb_id = int(p["i"])
            if history and kb_id in done_today:
                stats["spieler"] += 1
                continue
            detail = get(f"/v4/competitions/1/players/{kb_id}")
            time.sleep(DELAY)
            first, last = detail.get("fn") or "", detail.get("ln") or p.get("n")
            pid = matcher.match(team_id, f"{first} {last}".strip()) or matcher.match(team_id, last)
            upsert(session, KbPlayer, [{
                "kb_id": kb_id, "first_name": first or None, "last_name": last, "kb_team_id": kb_tid,
                "team_id": team_id, "player_id": pid, "position": p["pos"], "status": p.get("st"),
                "market_value": p.get("mv"), "mv_trend": p.get("mvt"), "total_points": detail.get("tp"),
                "avg_points": p.get("ap"), "image": p.get("pim"), "updated_at": datetime.now(timezone.utc),
            }], ["kb_id"])
            stats["spieler"] += 1
            stats["zugeordnet"] += pid is not None
            if history:
                rows = []
                for season in get(f"/v4/competitions/1/players/{kb_id}/performance").get("it", []):
                    for m in season.get("ph", []):
                        if "md" not in m or m.get("p") is None:
                            continue
                        kickoff = datetime.fromisoformat(m["md"].replace("Z", "+00:00"))
                        day = kickoff.astimezone(BERLIN).date()
                        minutes = int(re.sub(r"\D", "", str(m.get("mp", "0"))) or 0)
                        rows.append({"kb_id": kb_id, "kickoff": kickoff, "match_id": _match_for(matches, day, team_id, m.get("t1g"), m.get("t2g")),
                                     "season": season.get("ti", ""), "matchday": m.get("day", 0),
                                     "points": int(m["p"]), "minutes": minutes})
                time.sleep(DELAY)
                upsert(session, KbPoints, rows, ["kb_id", "kickoff"])
                stats["punkte"] += len(rows)
                mv = get(f"/v4/competitions/1/players/{kb_id}/marketvalue/{mv_days}").get("it", [])
                time.sleep(DELAY)
                # dt = Tage seit 1.1.1970
                upsert(session, KbMarketValue, [{"kb_id": kb_id, "day": date(1970, 1, 1) + timedelta(days=int(x["dt"])),
                                                 "value": x["mv"]} for x in mv], ["kb_id", "day"])
                stats["marktwerte"] += len(mv)
            session.commit()
        if progress:
            progress(kb_tid, len(roster))
    stats["nachgetragen"] = link_points(session)
    stats["neu_zugeordnet"] = relink_players(session)
    return stats


def ingest_league(session: Session) -> dict:
    """Transfermarkt und eigener Kader in der aktiven Liga (gewählt, sonst die erste). Einträge anderer Ligen
    werden entfernt: Auswertung, Aufstellung und Erinnerung sollen nur die aktive Liga sehen, sonst würden
    sich nach einem Ligawechsel Markt und Kader beider Ligen vermischen."""
    from fussballdb.db.models import KbLeagueEntry, KbLeagueInfo

    league_id = int(session_info_league())
    session.execute(delete(KbLeagueEntry))
    session.execute(delete(KbLeagueInfo))
    market = get(f"/v4/leagues/{league_id}/market").get("it", [])
    squad_resp = get(f"/v4/leagues/{league_id}/squad")
    squad = squad_resp.get("it", [])
    budget = get(f"/v4/leagues/{league_id}/me/budget").get("b")
    now = datetime.now(timezone.utc)
    for p in market:
        # u = anbietender Manager (fehlt bei Angeboten von Kickbase selbst), dt = eingestellt, exs = Sekunden bis
        # zum Ablauf (nur Kickbase-Angebote), ofc = Zahl der Gebote
        seller = ((p.get("u") or {}).get("n") or "").strip() or None
        listed = datetime.fromisoformat(p["dt"].replace("Z", "+00:00")) if p.get("dt") else None
        session.add(KbLeagueEntry(league_id=league_id, kb_id=int(p["i"]), kind="markt", price=p.get("prc"),
                                  expires_in=p.get("exs"), seller=seller, listed_at=listed, offers=p.get("ofc"),
                                  expires_at=now + timedelta(seconds=p["exs"]) if p.get("exs") else None))
    for p in squad:
        # lo = Platz in der aufgestellten Elf (0 = Torwart … 10), fehlt bei Bankspielern
        session.add(KbLeagueEntry(league_id=league_id, kb_id=int(p["i"]), kind="kader", price=p.get("mv"),
                                  lineup_pos=p.get("lo")))
    session.add(KbLeagueInfo(league_id=league_id, budget=budget, max_players=squad_resp.get("mppu")))
    return {"markt": len(market), "kader": len(squad), "budget": budget}


_refresh_lock = __import__("threading").Lock()
AUTO_REFRESH = timedelta(minutes=15)  # Markt beim Öffnen der Seite neu laden, wenn älter
MANUAL_COOLDOWN = timedelta(minutes=2)  # Knopf „Aktualisieren“: frühestens wieder nach dieser Zeit


def league_fetched_at() -> datetime | None:
    """Letzter Abruf von Markt, Kader und Budget (steht in der Datenbank, überlebt Neustarts)."""
    from fussballdb.db.session import engine

    with engine.connect() as conn:
        return conn.execute(text("SELECT max(fetched_at) FROM kb_league_info")).scalar()


def next_refresh() -> datetime | None:
    """Ab wann der Knopf wieder abrufen darf; None = sofort."""
    last = league_fetched_at()
    return last + MANUAL_COOLDOWN if last and last + MANUAL_COOLDOWN > datetime.now(timezone.utc) else None


def refresh_league(max_age: timedelta) -> bool:
    """Markt, Kader und Budget der Liga neu laden (3 Anfragen), wenn der letzte Abruf älter als max_age ist.
    Gleichzeitige Aufrufe laden nur einmal. Fehler gehen an den Aufrufer."""
    from fussballdb.db.session import session_scope

    if not _refresh_lock.acquire(blocking=False):
        return False
    try:
        last = league_fetched_at()
        if last is not None and last > datetime.now(timezone.utc) - max_age:
            return False
        with session_scope() as s:
            ingest_league(s)
        return True
    finally:
        _refresh_lock.release()


def refresh_league_if_stale(max_age: timedelta = AUTO_REFRESH) -> bool:
    """Beim Öffnen der Seite: der Markt ändert sich laufend (Angebote laufen ab, Spieler werden gekauft), der
    Tageslauf allein reicht dafür nicht. Fehler (kein Zugang, Kickbase nicht erreichbar) werden geschluckt: dann
    bleibt der letzte Stand stehen."""
    if not has_session():
        return False
    try:
        return refresh_league(max_age)
    except Exception:
        return False


def session_info_league() -> str:
    s = session()
    leagues = s.get("leagues") or []
    if not leagues:
        raise KickbaseAuthError("Keine Kickbase-Liga gefunden.")
    return s.get("league_id") or leagues[0]["id"]


def ingest_daily(session: Session) -> dict:
    """Schneller Tageslauf: Marktwert und Status aller Spieler (18 Teamprofile) plus Markt und Kader
    der eigenen Liga. Der Marktwert des Tages wird in kb_market_value fortgeschrieben."""
    from fussballdb.db.models import KbMarketValue, KbPlayer
    from fussballdb.ingest.upsert import upsert

    teams = _team_map(session)
    known = set(session.execute(select(KbPlayer.kb_id)).scalars())
    today = date.today()
    updated, new = 0, 0
    for kb_tid, team_id in teams.items():
        for p in get(f"/v4/competitions/1/teams/{kb_tid}/teamprofile")["it"]:
            kb_id = int(p["i"])
            if kb_id not in known:
                new += 1  # neue Spieler kommen mit dem nächsten vollständigen Lauf (Name, Zuordnung, Historie)
                continue
            upsert(session, KbPlayer, [{"kb_id": kb_id, "kb_team_id": kb_tid, "team_id": team_id, "status": p.get("st"),
                                        "market_value": p.get("mv"), "mv_trend": p.get("mvt"), "avg_points": p.get("ap"),
                                        "last_name": p.get("n"), "position": p["pos"],
                                        "updated_at": datetime.now(timezone.utc)}], ["kb_id"])
            if p.get("mv"):
                upsert(session, KbMarketValue, [{"kb_id": kb_id, "day": today, "value": p["mv"]}], ["kb_id", "day"])
            updated += 1
        time.sleep(DELAY)
    league = ingest_league(session)
    return {"aktualisiert": updated, "neu": new, **league}

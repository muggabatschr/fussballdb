from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Season(Base):
    __tablename__ = "season"

    id: Mapped[int] = mapped_column(primary_key=True)
    start_year: Mapped[int] = mapped_column(unique=True)
    label: Mapped[str] = mapped_column(String(9))  # "2026/27"


class Team(Base):
    __tablename__ = "team"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)  # Name laut OpenLigaDB
    aliases: Mapped[list["TeamAlias"]] = relationship(back_populates="team")


class TeamAlias(Base):
    """Name eines Teams in einer bestimmten Quelle (football-data, understat, openligadb, kurz)."""

    __tablename__ = "team_alias"
    __table_args__ = (UniqueConstraint("source", "alias"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("team.id"))
    source: Mapped[str] = mapped_column(String(20))
    alias: Mapped[str] = mapped_column(String(80))
    team: Mapped[Team] = relationship(back_populates="aliases")


class Match(Base):
    __tablename__ = "match"
    __table_args__ = (UniqueConstraint("season_id", "home_team_id", "away_team_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    season_id: Mapped[int] = mapped_column(ForeignKey("season.id"))
    matchday: Mapped[int]
    kickoff: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    home_team_id: Mapped[int] = mapped_column(ForeignKey("team.id"))
    away_team_id: Mapped[int] = mapped_column(ForeignKey("team.id"))
    home_goals: Mapped[int | None]
    away_goals: Mapped[int | None]
    ht_home_goals: Mapped[int | None]
    ht_away_goals: Mapped[int | None]
    finished: Mapped[bool] = mapped_column(Boolean, default=False)
    openligadb_id: Mapped[int | None] = mapped_column(unique=True)
    understat_id: Mapped[int | None] = mapped_column(unique=True)
    kicktipp_pos: Mapped[int | None]  # Reihenfolge im Spieltag wie bei Kicktipp (ingest/kicktipp.py)

    season: Mapped[Season] = relationship()
    home_team: Mapped[Team] = relationship(foreign_keys=[home_team_id])
    away_team: Mapped[Team] = relationship(foreign_keys=[away_team_id])


class MatchTeamStats(Base):
    """Kennzahlen eines Teams in einem Spiel. Pro Spiel genau zwei Zeilen."""

    __tablename__ = "match_team_stats"

    match_id: Mapped[int] = mapped_column(ForeignKey("match.id", ondelete="CASCADE"), primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("team.id"), primary_key=True)
    is_home: Mapped[bool]
    goals: Mapped[int | None]
    # Understat
    xg: Mapped[float | None] = mapped_column(Float)
    npxg: Mapped[float | None] = mapped_column(Float)
    xpts: Mapped[float | None] = mapped_column(Float)
    ppda: Mapped[float | None] = mapped_column(Float)  # gegnerische Pässe pro eigener Defensivaktion
    deep: Mapped[int | None]  # Pässe/Läufe bis ~20 m vor das Tor
    big_chances: Mapped[int | None]  # Schüsse mit xG >= 0.3 (aus Understat-Schüssen abgeleitet)
    # football-data.co.uk
    xg_fd: Mapped[float | None] = mapped_column(Float)  # xG laut football-data (erst ab 2026/27)
    shots: Mapped[int | None]
    shots_on_target: Mapped[int | None]
    corners: Mapped[int | None]
    fouls: Mapped[int | None]
    yellow_cards: Mapped[int | None]
    red_cards: Mapped[int | None]
    # sportschau.de (ingest/sportschau.py), ab 2014/15
    possession: Mapped[float | None] = mapped_column(Float)


class Shot(Base):
    __tablename__ = "shot"

    id: Mapped[int] = mapped_column(primary_key=True)  # Understat-Schuss-ID
    match_id: Mapped[int] = mapped_column(ForeignKey("match.id", ondelete="CASCADE"), index=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("team.id"))
    player: Mapped[str] = mapped_column(String(80))
    player_assisted: Mapped[str | None] = mapped_column(String(80))
    minute: Mapped[int]
    xg: Mapped[float] = mapped_column(Float)
    result: Mapped[str] = mapped_column(String(20))  # Goal, SavedShot, MissedShots, BlockedShot, ShotOnPost, OwnGoal
    situation: Mapped[str] = mapped_column(String(20))  # OpenPlay, FromCorner, SetPiece, DirectFreekick, Penalty
    shot_type: Mapped[str] = mapped_column(String(20))
    last_action: Mapped[str | None] = mapped_column(String(30))
    x: Mapped[float] = mapped_column(Float)
    y: Mapped[float] = mapped_column(Float)


class Odds(Base):
    __tablename__ = "odds"

    match_id: Mapped[int] = mapped_column(ForeignKey("match.id", ondelete="CASCADE"), primary_key=True)
    bookmaker: Mapped[str] = mapped_column(String(20), primary_key=True)  # B365, Avg, Max, ...
    is_closing: Mapped[bool] = mapped_column(primary_key=True)
    home: Mapped[float | None] = mapped_column(Float)
    draw: Mapped[float | None] = mapped_column(Float)
    away: Mapped[float | None] = mapped_column(Float)
    over25: Mapped[float | None] = mapped_column(Float)
    under25: Mapped[float | None] = mapped_column(Float)


class EloRating(Base):
    """Elo eines Teams vor und nach einem Spiel."""

    __tablename__ = "elo_rating"

    match_id: Mapped[int] = mapped_column(ForeignKey("match.id", ondelete="CASCADE"), primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("team.id"), primary_key=True)
    played_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    elo_before: Mapped[float] = mapped_column(Float)
    elo_after: Mapped[float] = mapped_column(Float)


class Prediction(Base):
    __tablename__ = "prediction"
    __table_args__ = (UniqueConstraint("match_id", "model_version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("match.id", ondelete="CASCADE"))
    model_version: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    p_home: Mapped[float] = mapped_column(Float)
    p_draw: Mapped[float] = mapped_column(Float)
    p_away: Mapped[float] = mapped_column(Float)
    exp_home_goals: Mapped[float] = mapped_column(Float)
    exp_away_goals: Mapped[float] = mapped_column(Float)
    p_over25: Mapped[float] = mapped_column(Float)
    p_btts: Mapped[float] = mapped_column(Float)
    # Stand der Daten, auf dem die Prognose beruht (live: Zeitpunkt der Berechnung,
    # rueckblick: Anpfiff des ersten Spiels des Spieltags)
    as_of: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    basis: Mapped[str | None] = mapped_column(String(12))  # live | rueckblick
    tip_home: Mapped[int | None]
    tip_away: Mapped[int | None]
    missing_home: Mapped[str | None] = mapped_column(String(400))  # angenommene Ausfälle (Stammspieler)
    missing_away: Mapped[str | None] = mapped_column(String(400))
    explanation: Mapped[str | None] = mapped_column(Text)  # JSON-Liste kurzer Sätze (model/explain.py)
    # Wahrscheinlichkeit jedes Ergebnisses 0:0 bis 9:9 (JSON, Zeile = Heimtore), passend zu p_home/p_draw/p_away;
    # daraus der Tipp nach der Punkteregel jeder Tipprunde (model/tips.py)
    score_probs: Mapped[str | None] = mapped_column(Text)


class SquadValue(Base):
    """Kaderwert (Transfermarkt) eines Teams zu einem Stichtag (1. eines Monats)."""

    __tablename__ = "squad_value"

    team_id: Mapped[int] = mapped_column(ForeignKey("team.id"), primary_key=True)
    stichtag: Mapped[date] = mapped_column(Date, primary_key=True)
    value_eur: Mapped[float] = mapped_column(Float)


class LineupSnapshot(Base):
    """Aufstellung laut Ligainsider zu einem Abrufzeitpunkt. Vor dem Spiel ist es die voraussichtliche
    Aufstellung (status 'vorschau'), danach die tatsächliche (status 'gespielt')."""

    __tablename__ = "lineup_snapshot"

    id: Mapped[int] = mapped_column(primary_key=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("team.id"), index=True)
    match_id: Mapped[int | None] = mapped_column(ForeignKey("match.id", ondelete="CASCADE"), index=True)
    match_kickoff: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(10))  # vorschau | gespielt
    role: Mapped[str] = mapped_column(String(12))  # start | alternative | bank
    position_row: Mapped[int | None]  # 1 = Tor, 2 = Abwehr, ... (Reihe im Spielfeld)
    player_name: Mapped[str] = mapped_column(String(80))
    ligainsider_id: Mapped[int] = mapped_column()
    player_id: Mapped[int | None] = mapped_column(ForeignKey("player.id"))


class PlayerInjury(Base):
    """Verletzungshistorie eines Spielers laut Transfermarkt (für den Rückblick-Test der Ausfälle)."""

    __tablename__ = "player_injury"
    __table_args__ = (UniqueConstraint("tm_player_id", "von", "injury"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    tm_player_id: Mapped[int] = mapped_column(index=True)
    player_name: Mapped[str] = mapped_column(String(80))
    player_id: Mapped[int | None] = mapped_column(ForeignKey("player.id"), index=True)  # Understat
    team_id: Mapped[int | None] = mapped_column(ForeignKey("team.id"))  # Verein zum Zeitpunkt der Verletzung
    injury: Mapped[str] = mapped_column(String(120))
    von: Mapped[date] = mapped_column(Date)
    bis: Mapped[date | None] = mapped_column(Date)  # leer = noch verletzt
    days: Mapped[int | None]
    missed_games: Mapped[int | None]


class UpdateLog(Base):
    """Protokoll der Update-Schritte (fussballdb ensure), damit Schritte nicht ständig wiederholt werden."""

    __tablename__ = "update_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    step: Mapped[str] = mapped_column(String(30), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ok: Mapped[bool | None]
    reason: Mapped[str | None] = mapped_column(String(300))
    message: Mapped[str | None] = mapped_column(String(1000))


class KbPlayer(Base):
    """Spieler laut Kickbase (aktueller Stand, täglich aktualisiert)."""

    __tablename__ = "kb_player"

    kb_id: Mapped[int] = mapped_column(primary_key=True)
    first_name: Mapped[str | None] = mapped_column(String(60))
    last_name: Mapped[str] = mapped_column(String(80))
    kb_team_id: Mapped[int]
    team_id: Mapped[int | None] = mapped_column(ForeignKey("team.id"))
    player_id: Mapped[int | None] = mapped_column(ForeignKey("player.id"), index=True)  # Understat
    position: Mapped[int]  # 1 TW, 2 ABW, 3 MF, 4 ST
    status: Mapped[int | None]  # 0 fit, sonst verletzt/angeschlagen/Aufbau
    market_value: Mapped[float | None] = mapped_column(Float)
    mv_trend: Mapped[int | None]  # 0 gleich, 1 steigt, 2 fällt
    total_points: Mapped[int | None]
    avg_points: Mapped[int | None]
    image: Mapped[str | None] = mapped_column(String(120))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class KbPoints(Base):
    """Kickbase-Punkte eines Spielers je Bundesliga-Spiel (aus der Performance-Historie)."""

    __tablename__ = "kb_points"

    kb_id: Mapped[int] = mapped_column(ForeignKey("kb_player.kb_id", ondelete="CASCADE"), primary_key=True)
    kickoff: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    match_id: Mapped[int | None] = mapped_column(ForeignKey("match.id"), index=True)
    season: Mapped[str] = mapped_column(String(9))
    matchday: Mapped[int]
    points: Mapped[int]
    minutes: Mapped[int]


class KbMarketValue(Base):
    __tablename__ = "kb_market_value"

    kb_id: Mapped[int] = mapped_column(ForeignKey("kb_player.kb_id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    value: Mapped[float] = mapped_column(Float)


class KbLeagueEntry(Base):
    """Stand in der eigenen Kickbase-Liga: Spieler auf dem Transfermarkt bzw. im eigenen Kader."""

    __tablename__ = "kb_league_entry"

    league_id: Mapped[int] = mapped_column(primary_key=True)
    kb_id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(10), primary_key=True)  # markt | kader
    price: Mapped[float | None] = mapped_column(Float)
    expires_in: Mapped[int | None]  # Sekunden bis Ablauf des Angebots
    lineup_pos: Mapped[int | None]  # nur Kader: Platz 0–10 in der aufgestellten Elf, None = Bank
    seller: Mapped[str | None] = mapped_column(String(60))  # nur Markt: anbietender Manager, None = Kickbase
    listed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # nur Markt: seit wann angeboten
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # nur Markt: Ablauf (Kickbase-Angebote)
    offers: Mapped[int | None]  # nur Markt: Zahl der Gebote
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class KbLeagueInfo(Base):
    """Eigener Stand in der Kickbase-Liga: Budget (negativ = am Spieltag keine Punkte) und Kadergrenze."""

    __tablename__ = "kb_league_info"

    league_id: Mapped[int] = mapped_column(primary_key=True)
    budget: Mapped[float | None] = mapped_column(Float)
    max_players: Mapped[int | None]
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# --- Europa (Champions League) ----------------------------------------------------------------
# Eigene Tabellen, unabhängig von den Bundesliga-Tabellen. Ligaspiele aus ganz Europa dienen nur dazu,
# Teams verschiedener Länder vergleichbar zu machen (europaweite Elo).


class EuTeam(Base):
    """Verein in der Europa-Wertung. tm_id ist gesetzt für Europapokal-Teilnehmer (Transfermarkt)."""

    __tablename__ = "eu_team"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    country: Mapped[str | None] = mapped_column(String(8))  # football-data-Liga (E0, SP1, …) oder Land
    tm_id: Mapped[int | None] = mapped_column(unique=True)


class EuTeamAlias(Base):
    """Name eines Vereins in einer Quelle: fd:<Liga> (football-data), oldb (OpenLigaDB), tm (Transfermarkt)."""

    __tablename__ = "eu_team_alias"
    __table_args__ = (UniqueConstraint("source", "alias"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("eu_team.id"))
    source: Mapped[str] = mapped_column(String(12))
    alias: Mapped[str] = mapped_column(String(80))


class EuMatch(Base):
    """Spiel einer Liga (competition = football-data-Kürzel) oder im Europapokal (CL, EL)."""

    __tablename__ = "eu_match"
    __table_args__ = (UniqueConstraint("competition", "source_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    competition: Mapped[str] = mapped_column(String(8), index=True)
    season: Mapped[int] = mapped_column(index=True)  # Startjahr
    round_no: Mapped[int | None]  # Spieltag bzw. Runde (OpenLigaDB groupOrderID)
    round_name: Mapped[str | None] = mapped_column(String(40))
    kickoff: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    home_id: Mapped[int] = mapped_column(ForeignKey("eu_team.id"))
    away_id: Mapped[int] = mapped_column(ForeignKey("eu_team.id"))
    home_goals: Mapped[int | None]
    away_goals: Mapped[int | None]
    finished: Mapped[bool] = mapped_column(Boolean, default=False)
    neutral: Mapped[bool] = mapped_column(Boolean, default=False)  # Finale
    source_id: Mapped[str] = mapped_column(String(60))
    home_xg: Mapped[float | None] = mapped_column(Float)  # nur Champions League, von FotMob
    away_xg: Mapped[float | None] = mapped_column(Float)
    fotmob_id: Mapped[int | None]


class EuSquadValue(Base):
    __tablename__ = "eu_squad_value"

    team_id: Mapped[int] = mapped_column(ForeignKey("eu_team.id"), primary_key=True)
    stichtag: Mapped[date] = mapped_column(Date, primary_key=True)
    value_eur: Mapped[float] = mapped_column(Float)


class EuPrediction(Base):
    """Prognose für ein Europapokal-Spiel (live oder rueckblick, wie bei der Bundesliga)."""

    __tablename__ = "eu_prediction"
    __table_args__ = (UniqueConstraint("match_id", "basis"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("eu_match.id", ondelete="CASCADE"))
    basis: Mapped[str] = mapped_column(String(12))
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    model_version: Mapped[str] = mapped_column(String(40))
    p_home: Mapped[float] = mapped_column(Float)
    p_draw: Mapped[float] = mapped_column(Float)
    p_away: Mapped[float] = mapped_column(Float)
    exp_home_goals: Mapped[float] = mapped_column(Float)
    exp_away_goals: Mapped[float] = mapped_column(Float)
    elo_home: Mapped[float | None] = mapped_column(Float)
    elo_away: Mapped[float | None] = mapped_column(Float)
    value_home: Mapped[float | None] = mapped_column(Float)
    value_away: Mapped[float | None] = mapped_column(Float)
    tip_home: Mapped[int | None]
    tip_away: Mapped[int | None]
    explanation: Mapped[str | None] = mapped_column(Text)


class TvListing(Base):
    """TV-Sender eines Spiels je Land laut FotMob-TV-Programm. competition: BL (match) oder CL (eu_match)."""

    __tablename__ = "tv_listing"
    __table_args__ = (UniqueConstraint("competition", "match_id", "country"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    competition: Mapped[str] = mapped_column(String(4))
    match_id: Mapped[int] = mapped_column(index=True)
    country: Mapped[str] = mapped_column(String(2))  # DE | AT
    channels: Mapped[str] = mapped_column(Text)  # JSON-Liste der Sendernamen wie bei FotMob
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EuAbsence(Base):
    """Verletzte und Gesperrte der CL-Teams laut Transfermarkt (Vereinsseite "Sperren und Verletzungen").
    Jeder Abruf bleibt erhalten; active = Stand des letzten Abrufs. value_share = Anteil am Kaderwert."""

    __tablename__ = "eu_absence"

    id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("eu_team.id"), index=True)
    tm_player_id: Mapped[int | None]
    player_name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(12))  # verletzt | gesperrt
    reason: Mapped[str | None] = mapped_column(String(120))
    until: Mapped[str | None] = mapped_column(String(20))  # "bis voraussichtlich" wie angegeben
    value_eur: Mapped[float | None] = mapped_column(Float)
    value_share: Mapped[float | None] = mapped_column(Float)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class KbSession(Base):
    """Kickbase-Anmeldung (nur Token, nie das Passwort). Eine Zeile; in der Datenbank, damit Web-App (Docker)
    und Terminal dieselbe Anmeldung nutzen."""

    __tablename__ = "kb_session"

    id: Mapped[int] = mapped_column(primary_key=True)
    token: Mapped[str] = mapped_column(Text)
    expires: Mapped[str | None] = mapped_column(String(40))
    leagues: Mapped[str] = mapped_column(Text)  # JSON [{id, name}]
    league_id: Mapped[str | None] = mapped_column(String(20))  # gewählte Liga, sonst die erste
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# Spalten, die nach dem ersten Anlegen dazugekommen sind (create_all ergänzt keine Spalten)
MIGRATIONS = [
    "ALTER TABLE kb_league_entry ADD COLUMN IF NOT EXISTS lineup_pos integer",
    "ALTER TABLE kb_league_entry ADD COLUMN IF NOT EXISTS seller varchar(60)",
    "ALTER TABLE kb_league_entry ADD COLUMN IF NOT EXISTS listed_at timestamptz",
    "ALTER TABLE kb_league_entry ADD COLUMN IF NOT EXISTS expires_at timestamptz",
    "ALTER TABLE kb_league_entry ADD COLUMN IF NOT EXISTS offers integer",
    # Spielberichte (reports.py): Text, Volltextindex (Deutsch) und Embedding für die Suche
    "CREATE EXTENSION IF NOT EXISTS vector",
    """CREATE TABLE IF NOT EXISTS match_report (
        match_id integer PRIMARY KEY REFERENCES match(id) ON DELETE CASCADE,
        season integer NOT NULL, matchday integer NOT NULL, kickoff timestamptz NOT NULL,
        home_id integer NOT NULL, away_id integer NOT NULL, text text NOT NULL,
        tsv tsvector GENERATED ALWAYS AS (to_tsvector('german', text)) STORED,
        embedding vector(768), embed_model varchar(80), updated_at timestamptz NOT NULL DEFAULT now())""",
    "CREATE INDEX IF NOT EXISTS match_report_tsv ON match_report USING gin (tsv)",
    "CREATE INDEX IF NOT EXISTS match_report_emb ON match_report USING hnsw (embedding vector_cosine_ops)",
    "CREATE INDEX IF NOT EXISTS match_report_teams ON match_report (home_id, away_id, season)",
    # Nachrichten je Verein (ingest/news.py): nur Überschrift, Quelle, Datum, Link; Volltext und Embedding
    """CREATE TABLE IF NOT EXISTS news_item (
        id serial PRIMARY KEY, team_id integer NOT NULL REFERENCES team(id) ON DELETE CASCADE,
        title text NOT NULL, link text, source varchar(120), source_url varchar(200), kind varchar(10),
        published_at timestamptz NOT NULL, fetched_at timestamptz NOT NULL DEFAULT now(),
        tsv tsvector GENERATED ALWAYS AS (to_tsvector('german', title)) STORED,
        embedding vector(768), embed_model varchar(80), UNIQUE (team_id, title))""",
    "CREATE INDEX IF NOT EXISTS news_item_tsv ON news_item USING gin (tsv)",
    "CREATE INDEX IF NOT EXISTS news_item_team ON news_item (team_id, published_at DESC)",
    # Stilprofil der Presse (press_style.py): Versionen mit Änderungen, die die Spielberichte betreffen
    """CREATE TABLE IF NOT EXISTS press_style (
        id serial PRIMARY KEY, created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
        profile jsonb NOT NULL, changes jsonb NOT NULL DEFAULT '[]')""",
    "ALTER TABLE match ADD COLUMN IF NOT EXISTS kicktipp_pos integer",
    "ALTER TABLE match_page ADD COLUMN IF NOT EXISTS colors text",
    "ALTER TABLE match_page ADD COLUMN IF NOT EXISTS chances text",
    "ALTER TABLE prediction ADD COLUMN IF NOT EXISTS score_probs text",
    "ALTER TABLE eu_match ADD COLUMN IF NOT EXISTS home_xg double precision",
    "ALTER TABLE eu_match ADD COLUMN IF NOT EXISTS away_xg double precision",
    "ALTER TABLE eu_match ADD COLUMN IF NOT EXISTS fotmob_id integer",
    "ALTER TABLE prediction ADD COLUMN IF NOT EXISTS as_of timestamptz",
    "ALTER TABLE prediction ADD COLUMN IF NOT EXISTS basis varchar(12)",
    "ALTER TABLE prediction ADD COLUMN IF NOT EXISTS tip_home integer",
    "ALTER TABLE prediction ADD COLUMN IF NOT EXISTS tip_away integer",
    "ALTER TABLE prediction ADD COLUMN IF NOT EXISTS missing_home varchar(400)",
    "ALTER TABLE prediction ADD COLUMN IF NOT EXISTS missing_away varchar(400)",
    "ALTER TABLE prediction ADD COLUMN IF NOT EXISTS explanation text",
]


class Player(Base):
    __tablename__ = "player"

    id: Mapped[int] = mapped_column(primary_key=True)  # Understat-Spieler-ID
    name: Mapped[str] = mapped_column(String(80), index=True)


class PlayerMatch(Base):
    """Einsatz eines Spielers in einem Spiel (Understat-Kader). Ergibt die Aufstellungen."""

    __tablename__ = "player_match"

    match_id: Mapped[int] = mapped_column(ForeignKey("match.id", ondelete="CASCADE"), primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("player.id"), primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("team.id"), index=True)
    position: Mapped[str] = mapped_column(String(10))  # GK, DC, AML, FW, Sub ...
    started: Mapped[bool]
    minutes: Mapped[int]
    goals: Mapped[int]
    assists: Mapped[int]
    shots: Mapped[int]
    key_passes: Mapped[int]
    xg: Mapped[float] = mapped_column(Float)
    xa: Mapped[float] = mapped_column(Float)
    xg_chain: Mapped[float] = mapped_column(Float)  # xG aller Angriffe, an denen er beteiligt war
    xg_buildup: Mapped[float] = mapped_column(Float)
    yellow_cards: Mapped[int]
    red_cards: Mapped[int]


class PlayerAbsence(Base):
    """Ausfälle (Verletzung/Krankheit von Transfermarkt, Sperren abgeleitet aus Karten).
    Jeder Abruf ist ein Schnappschuss, ältere Einträge werden auf active=False gesetzt."""

    __tablename__ = "player_absence"

    id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("team.id"), index=True)
    player_id: Mapped[int | None] = mapped_column(ForeignKey("player.id"))
    player_name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(12))  # injury | suspension
    reason: Mapped[str | None] = mapped_column(String(120))
    expected_return: Mapped[str | None] = mapped_column(String(40))
    market_value: Mapped[str | None] = mapped_column(String(30))
    source: Mapped[str] = mapped_column(String(20))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    active: Mapped[bool] = mapped_column(default=True, index=True)


class MatchExtraStats(Base):
    """Teamwerte je Spiel von sportschau.de (ingest/sportschau.py, competition BL → match, sonst eu_match):
    Laufleistung und Sprints (nur Bundesliga), Ballbesitz, Zweikämpfe, Pässe. Zwei Zeilen je Spiel, auch leer,
    wenn die Sportschau nichts hat."""

    __tablename__ = "match_extra_stats"
    __table_args__ = (UniqueConstraint("competition", "match_id", "is_home"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    competition: Mapped[str] = mapped_column(String(4))
    match_id: Mapped[int] = mapped_column(index=True)
    is_home: Mapped[bool]
    sportschau_id: Mapped[int | None]
    distance_km: Mapped[float | None] = mapped_column(Float)
    sprints: Mapped[int | None]
    possession: Mapped[float | None] = mapped_column(Float)  # in %
    duels_won_pct: Mapped[float | None] = mapped_column(Float)
    passes: Mapped[int | None]
    pass_pct: Mapped[float | None] = mapped_column(Float)  # angekommene Pässe in %
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PlayerTracking(Base):
    """Laufleistung (km) und Höchstgeschwindigkeit (km/h) je Spieler und Spiel von sportschau.de (nur Bundesliga)."""

    __tablename__ = "player_tracking"
    __table_args__ = (UniqueConstraint("competition", "match_id", "is_home", "player"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    competition: Mapped[str] = mapped_column(String(4))
    match_id: Mapped[int] = mapped_column(index=True)
    is_home: Mapped[bool]
    player: Mapped[str] = mapped_column(String(80))
    minutes: Mapped[int | None]
    distance_km: Mapped[float | None] = mapped_column(Float)
    top_speed: Mapped[float | None] = mapped_column(Float)


class MatchVenue(Base):
    """Spielort je Spiel laut FotMob-Spielseite (competition BL → match, sonst eu_match). Solange das Spiel offen
    ist, wird er bei jedem Update neu geladen; danach bleibt er eingefroren (frozen), damit Name und Kapazität
    so bleiben, wie sie am Spieltag waren."""

    __tablename__ = "match_venue"
    __table_args__ = (UniqueConstraint("competition", "match_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    competition: Mapped[str] = mapped_column(String(4))
    match_id: Mapped[int] = mapped_column(index=True)
    fotmob_id: Mapped[int | None]
    stadium: Mapped[str] = mapped_column(String(120))
    city: Mapped[str | None] = mapped_column(String(80))
    country: Mapped[str | None] = mapped_column(String(60))
    capacity: Mapped[int | None]
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    frozen: Mapped[bool] = mapped_column(Boolean, default=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MatchPage(Base):
    """Aufstellung (Formation, Positionen auf dem Feld, Noten, Tore, Karten, Wechsel) und Momentum je Spiel von
    der FotMob-Spielseite (competition BL → match, sonst eu_match). Offene Spiele werden kurz vor dem Anpfiff neu
    geladen (voraussichtliche, dann offizielle Aufstellung), gespielte einmal danach und dann eingefroren."""

    __tablename__ = "match_page"
    __table_args__ = (UniqueConstraint("competition", "match_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    competition: Mapped[str] = mapped_column(String(4))
    match_id: Mapped[int] = mapped_column(index=True)
    fotmob_id: Mapped[int]
    lineup_type: Mapped[str | None] = mapped_column(String(20))  # standard | predicted | …
    lineup: Mapped[str | None] = mapped_column(Text)  # JSON {"home": Team, "away": Team}, siehe ingest/matchpage.py
    momentum: Mapped[str | None] = mapped_column(Text)  # JSON [[Minute, Wert]], Wert > 0 = Heimteam drückt
    events: Mapped[str | None] = mapped_column(Text)  # JSON [{minute, home, type, player, score}] Tore und Platzverweise
    colors: Mapped[str | None] = mapped_column(Text)  # JSON Teamfarben {hell: {home, away}, dunkel: {…}, schrift…}
    chances: Mapped[str | None] = mapped_column(Text)  # JSON Schüsse ab CHANCE_XG [{minute, heim, xg, ergebnis, …}]
    frozen: Mapped[bool] = mapped_column(Boolean, default=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MatchWeather(Base):
    """Wetter am Stadion zur Spielzeit (Stunde nach dem Anpfiff) von Open-Meteo. Vor dem Spiel Vorhersage,
    danach gemessen (Reanalyse) und eingefroren."""

    __tablename__ = "match_weather"
    __table_args__ = (UniqueConstraint("competition", "match_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    competition: Mapped[str] = mapped_column(String(4))
    match_id: Mapped[int] = mapped_column(index=True)
    kind: Mapped[str] = mapped_column(String(12))  # vorhersage | gemessen
    temp_c: Mapped[float | None] = mapped_column(Float)
    precip_mm: Mapped[float | None] = mapped_column(Float)
    precip_prob: Mapped[float | None] = mapped_column(Float)  # nur bei der Vorhersage
    wind_kmh: Mapped[float | None] = mapped_column(Float)
    weather_code: Mapped[int | None]  # WMO-Code (0 klar … 95 Gewitter)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TipRound(Base):
    """Kicktipp-Tipprunde mit ihrer Punkteregel (von der öffentlichen Seite /<runde>/spielregeln gelesen oder von
    Hand eingetragen). Tipps und Punkte lassen sich je Runde anzeigen (model/tips.py)."""

    __tablename__ = "tip_round"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True)  # Name in der Kicktipp-URL
    name: Mapped[str] = mapped_column(String(120))
    url: Mapped[str | None] = mapped_column(String(200))
    win_tendency: Mapped[int]
    win_diff: Mapped[int]
    exact: Mapped[int]
    draw_tendency: Mapped[int]
    competition: Mapped[str] = mapped_column(String(4), default="BL")
    lead_minutes: Mapped[int | None]  # Tippschluss so viele Minuten vor dem Anpfiff
    bonus_points: Mapped[int | None]  # Punkte je richtiger Bonusfrage (Extratipps), None = keine
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

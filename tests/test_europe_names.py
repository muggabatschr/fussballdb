from types import SimpleNamespace

from fussballdb.ingest.europe import EuTeams, _core


def teams(aliases: dict[str, int]) -> EuTeams:
    t = EuTeams.__new__(EuTeams)  # ohne Datenbank
    t.session = SimpleNamespace(add=lambda obj: None)
    t.by_alias = {("oldb", a): tid for a, tid in aliases.items()}
    return t


def test_renamed_clubs_found_by_core_name():
    t = teams({"Sturm Graz": 1, "Ajax Amsterdam": 2, "Real Madrid": 3, "Real Betis": 4})
    assert t.oldb("SK Puntigamer Sturm Graz") == 1 and t.oldb("AFC Ajax") == 2
    assert ("oldb", "AFC Ajax") in t.by_alias  # gemerkt


def test_ambiguous_or_unknown_name_still_fails():
    t = teams({"Real Madrid": 3, "Real Betis": 4})
    for name in ("Real", "Excelsior Rotterdam"):
        try:
            t.oldb(name)
        except ValueError:
            continue
        raise AssertionError(name)


def test_core_drops_prefixes_and_accents():
    assert _core("FK Bodö/Glimt") == {"bodo", "glimt"}

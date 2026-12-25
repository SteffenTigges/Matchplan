"""Datenjob: holt Spielplan, Tabelle und Aufstellungen und schreibt die JSON-Dateien für die App."""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from . import probe
from .forecast import run_forecast
from .referees import build_referees
from .scorers import build_links
from .scouting import build_report
from .similar import build_similar, group_of
from .stars import LEAGUES, same_age, stats_rating_url, top_rated
from .fotmob import FORMAT_VERSION, LEAGUE_STATS_URL, LEAGUE_URL, next_data, parse_pressing, referee, team_stat_url, parse_league, parse_match, parse_player, player_url
from .history import append_history, diff_lineups
from .ligainsider import Player, Slot, TeamLineup, diagnose, parse_lineup_page
from .teamstats import add_pressing, aggregate, build_teamstats
from .openligadb import current_matchday, matchday_url, table_url, transform_matches, transform_table
from .probe import Fetcher
from .teams import TEAMS, team_by_key

SEASON = 2026
PAUSE_S = 2.0


def _read(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _lineup_from_dict(d: dict) -> TeamLineup:
    p = lambda x: Player(x["id"], x["name"], x.get("photo"))  # noqa: E731
    rows = [[Slot(p(s["player"]), [p(a) for a in s["alternatives"]]) for s in row] for row in d["rows"]]
    return TeamLineup(d["team"], d["formation"], rows, d["missing"], d.get("updated_label"), d.get("opponent"), d.get("home"))


SETTLE = timedelta(hours=48)
RETRY_INCOMPLETE = timedelta(days=14)  # unvollständige FotMob-Seiten so lange erneut versuchen
CORE_STATS = {"expected_goals", "passes", "total_shots"}
REF_AHEAD = timedelta(days=6)
PLAYER_FORMAT = 2  # 2: mit Saisonwerten aus der Karriere
BUDGET_S = 11 * 60  # Spielerseiten nur, solange der Lauf jünger ist (Rest beim nächsten Lauf)
STAR_LIST_FRESH, STAR_FRESH, STAR_CAP, STAR_RATING = timedelta(days=7), timedelta(days=30), 30, 7.2
PLAYER_CAP = 120  # Spielerseiten pro Lauf (≈ 4 min); alle ~420 Profile nach etwa vier Läufen
PLAYER_FRESH = timedelta(days=7)  # so lange nach dem letzten Anstoß wird ein Spieltag noch nachgeladen


def _settled(matches: list[dict], now: datetime) -> bool:
    if not matches or not all(m["finished"] for m in matches):
        return False
    last = max(m["kickoff"] for m in matches if m.get("kickoff"))
    return now - datetime.fromisoformat(last.replace("Z", "+00:00")) > SETTLE


def _fits(lu: TeamLineup, key: str, match: dict | None) -> bool:
    """Passt die Ligainsider-Aufstellung zum Spiel dieses Spieltags?"""
    if match is None:
        return False
    if lu.home is not None and lu.home != (match["home"] == key):
        return False
    if lu.opponent:
        other = team_by_key(match["away"] if match["home"] == key else match["home"])
        return other.name.startswith(lu.opponent) or lu.opponent.startswith(other.name)
    return True


def _update_fotmob(out: Path, get: Callable[[str], str], matchdays: dict[int, list[dict]], now: datetime, at: str, status: dict) -> None:
    """FotMob-Spielstatistik für beendete Spiele holen (nur fehlende oder frisch beendete) und Saisonwerte rechnen."""
    by_teams = {(md, m["home"], m["away"]): m for md, ms in matchdays.items() for m in ms}
    by_id = {m["id"]: m for ms in matchdays.values() for m in ms}
    errors: list[str] = []
    unmatched = 0
    try:
        data = next_data(get(LEAGUE_URL))
        if data is None:
            raise RuntimeError("Keine eingebetteten Daten auf der Ligaseite")
        fixtures = parse_league(data)
    except Exception as e:
        errors.append(f"Ligaseite: {e}")
        fixtures = []
    for fm in fixtures:
        if not fm["finished"]:
            continue
        om = by_teams.get((fm["round"], fm["home"], fm["away"]))
        if om is None:
            unmatched += 1
            continue
        path = out / "fotmob" / f"{om['id']}.json"
        kickoff = datetime.fromisoformat((fm["kickoff"] or "1970-01-01T00:00:00Z").replace("Z", "+00:00"))
        if path.exists() and now - kickoff > SETTLE:
            old = _read(path) or {}
            current_format = old.get("v") == FORMAT_VERSION
            complete = bool(old.get("stats")) and bool(old.get("shots"))
            if current_format and (complete or now - kickoff > RETRY_INCOMPLETE):
                continue
        try:
            nd = next_data(get(fm["url"]))
            if nd is None:
                raise RuntimeError("Keine eingebetteten Daten")
            parsed = parse_match(nd)
            if parsed["fm_id"] != fm["fm_id"]:
                raise RuntimeError(f"Seite zeigt ein anderes Spiel ({parsed['fm_id']})")
            _write(path, {**parsed, "oldb_id": om["id"], "matchday": fm["round"], "season": SEASON})
        except Exception as e:  # alte Datei bleibt stehen
            errors.append(f"{fm['home']}–{fm['away']}: {e}")

    # Schiedsrichter-Ansetzung der nächsten Tage (FotMob trägt sie erst kurz vorher ein)
    upcoming: dict[str, dict] = {}
    ref_failed = 0
    old_up = (_read(out / "referees.json") or {}).get("upcoming", {})
    for fm in fixtures:
        if fm["finished"] or not fm.get("kickoff"):
            continue
        om = by_teams.get((fm["round"], fm["home"], fm["away"]))
        kick = datetime.fromisoformat(fm["kickoff"].replace("Z", "+00:00"))
        if om is None or not (timedelta(0) < kick - now <= REF_AHEAD):
            continue
        if str(om["id"]) in old_up:
            upcoming[str(om["id"])] = old_up[str(om["id"])]
            continue
        try:
            nd = next_data(get(f"https://www.fotmob.com/match/{fm['fm_id']}"))
            ref = referee(nd) if nd else None
            if ref:
                upcoming[str(om["id"])] = ref
        except Exception:  # Ansetzung ist ein Zusatz; ein Fehlschlag macht die Spieldaten nicht ungültig
            ref_failed += 1

    pairs = []
    lacking = 0
    for f in sorted((out / "fotmob").glob("*.json")) if (out / "fotmob").exists() else []:
        fmd = _read(f)
        if fmd and fmd.get("season") == SEASON and fmd.get("oldb_id") in by_id:
            pairs.append((by_id[fmd["oldb_id"]], fmd))
            if not CORE_STATS <= set(fmd.get("stats") or {}):
                lacking += 1
    pressing: dict = {}
    try:
        url = team_stat_url(next_data(get(LEAGUE_STATS_URL)) or {}, "poss_won_att_3rd_team")
        if url:
            pressing = parse_pressing(get(url))
    except Exception:  # Zusatzwert: ohne ihn bleiben nur diese Zeilen leer
        pass
    if pairs:
        values = aggregate(pairs)
        add_pressing(values, pressing)
        _write(out / "teamstats.json", {"updated_at": at, **build_teamstats(values)})
        _write(out / "referees.json", {"updated_at": at, **build_referees(pairs, upcoming)})
    note = f"{len(pairs)} Spiele ausgewertet" + (f", {unmatched} Spiel ohne Zuordnung" if unmatched == 1 else f", {unmatched} Spiele ohne Zuordnung" if unmatched else "")
    if not pressing:
        note += ", Ballgewinne nicht abrufbar"
    if upcoming or ref_failed:
        note += f", {len(upcoming)} Schiedsrichter angesetzt" + (f" ({ref_failed} Abrufe fehlgeschlagen)" if ref_failed else "")
    if lacking:
        note += f", {lacking} ohne Kernwerte (xG, Pässe oder Schüsse fehlen – Format geändert?)"
    status["fotmob"] = {"ok": not errors, "at": at, "error": "; ".join(errors) or None, "note": note}


def _update_stars(out: Path, get: Callable[[str], str], now: datetime, at: str, status: dict) -> None:
    """Topspieler der Premier League, LaLiga, Serie A und Ligue 1 samt Werdegang (für Vergleiche im selben Alter)."""
    idx = _read(out / "stars.json") or {}
    errors = []
    if not idx.get("fetched_at") or now - datetime.fromisoformat(idx["fetched_at"]) > STAR_LIST_FRESH:
        found = []
        for lid, slug in LEAGUES.items():
            try:
                url = stats_rating_url(next_data(get(f"https://www.fotmob.com/leagues/{lid}/stats/{slug}")) or {})
                if not url:
                    raise RuntimeError("keine Notenliste")
                found += [{**r, "league_id": lid} for r in top_rated(get(url))]
            except Exception as e:
                errors.append(f"Liga {lid}: {e}")
        if found:
            idx = {"fetched_at": at, "players": found}
            _write(out / "stars.json", idx)
    due = []
    for r in idx.get("players", []):
        prof = _read(out / "stars" / f"{r['id']}.json")
        if not prof or prof.get("v") != PLAYER_FORMAT or now - datetime.fromisoformat(prof["fetched_at"]) > STAR_FRESH:
            due.append(r)
    for r in due[:STAR_CAP]:
        if _over_budget():
            break
        try:
            nd = next_data(get(player_url(r["id"])))
            if nd is None:
                raise RuntimeError("Keine eingebetteten Daten")
            _write(out / "stars" / f"{r['id']}.json", {**parse_player(nd), "v": PLAYER_FORMAT, "fetched_at": at,
                                                        "star_rating": r.get("rating"), "star_league": r.get("league_id")})
        except Exception as e:
            errors.append(f"{r['id']}: {e}")
    have = len(list((out / "stars").glob("*.json"))) if (out / "stars").exists() else 0
    status["vorbilder"] = {"ok": not errors or have > 0, "at": at, "error": "; ".join(errors[:4]) or None,
                           "note": f"{have} von {len(idx.get('players', []))} Topspielern anderer Ligen geladen"}


def _update_players(out: Path, get: Callable[[str], str], now: datetime, at: str, status: dict) -> None:
    """Spieler aus den FotMob-Spieldateien sammeln, fällige Profile laden, Index schreiben."""
    seen: dict[int, dict] = {}
    files = sorted((out / "fotmob").glob("*.json")) if (out / "fotmob").exists() else []
    for f in files:
        m = _read(f) or {}
        if m.get("season") != SEASON:
            continue
        for p in m.get("players") or []:
            if not p.get("id") or not p.get("minutes"):
                continue
            e = seen.setdefault(p["id"], {"id": p["id"], "name": p.get("name"), "team": p.get("team"), "minutes": 0, "apps": 0, "ratings": [], "md": -1})
            e["minutes"] += p["minutes"]
            e["apps"] += 1
            if p.get("rating") is not None:
                e["ratings"].append(p["rating"])
            if m.get("matchday", 0) >= e["md"]:
                e["md"], e["team"], e["name"] = m.get("matchday", 0), p.get("team"), p.get("name")

    def fetched(pid: int) -> datetime | None:
        prof = _read(out / "players" / f"{pid}.json")
        if not prof or not prof.get("fetched_at") or prof.get("v") != PLAYER_FORMAT:
            return None  # fehlt oder altes Format (z. B. ohne Saisonwerte): neu laden
        return datetime.fromisoformat(prof["fetched_at"])

    due = []
    for pid in seen:
        t = fetched(pid)
        if t is None or now - t > PLAYER_FRESH:
            due.append((t or datetime.min.replace(tzinfo=now.tzinfo), pid))
    errors = []
    for _, pid in sorted(due)[:PLAYER_CAP]:
        if _over_budget():
            break
        try:
            nd = next_data(get(player_url(pid)))
            if nd is None:
                raise RuntimeError("Keine eingebetteten Daten")
            _write(out / "players" / f"{pid}.json", {**parse_player(nd), "v": PLAYER_FORMAT, "fetched_at": at})
        except Exception as e:
            errors.append(f"{pid}: {e}")

    index, fresh = [], 0
    for pid, e in seen.items():
        prof = _read(out / "players" / f"{pid}.json") or {}
        if prof.get("fetched_at") and prof.get("v") == PLAYER_FORMAT and now - datetime.fromisoformat(prof["fetched_at"]) <= PLAYER_FRESH:
            fresh += 1
        main = next((p for p in prof.get("positions") or [] if p.get("main")), None)
        team = prof["team"] if prof else e["team"]  # Profil kennt den aktuellen Verein (auch außerhalb der Liga)
        index.append({"id": pid, "name": e["name"], "team": team, "team_name": prof.get("team_name"), "pos": main["short"] if main else None,
                      "age": prof.get("age"), "minutes": e["minutes"], "apps": e["apps"],
                      "rating": round(sum(e["ratings"]) / len(e["ratings"]), 2) if e["ratings"] else None})
    if index:
        index.sort(key=lambda x: (x["team"] or "", -x["minutes"]))
        _write(out / "players.json", {"updated_at": at, "players": index})
    try:
        _update_stars(out, get, now, at, status)
    except Exception as e:
        status["vorbilder"] = {"ok": False, "at": at, "error": f"{type(e).__name__}: {e}"}
    try:
        profiles = [x for x in (_read(f) for f in sorted((out / "players").glob("*.json"))) if x and x.get("id")] if (out / "players").exists() else []
        rows = {r["id"]: {"minutes": r["minutes"], "rating": r["rating"]} for r in index}
        sim = build_similar(profiles, rows)
        stars = [x for x in (_read(f) for f in sorted((out / "stars").glob("*.json"))) if x and x.get("id")] if (out / "stars").exists() else []
        models = stars + [{**p, "star_rating": rows[p["id"]]["rating"]} for p in profiles
                          if (p.get("age") or 0) >= 25 and p["id"] in rows and (rows[p["id"]]["rating"] or 0) >= STAR_RATING]
        season_name = f"{SEASON}/{SEASON + 1}"
        for p in profiles:
            if p["id"] in sim:
                sim[p["id"]]["same_age"] = same_age(p, models, season_name, group_of)
        _write(out / "similar.json", {"updated_at": at, "players": {str(k): v for k, v in sim.items()}})
        status["vergleiche"] = {"ok": True, "at": at, "error": None,
                                "note": f"{sum(1 for v in sim.values() if v['style'])} Spieler mit Stil-Vergleich, {sum(1 for v in sim.values() if v['could_be'])} mit Wirkungs-Vergleich, "
                                        f"{sum(1 for v in sim.values() if v.get('same_age'))} mit Vergleich im selben Alter ({len(models)} Vorbilder)"}
    except Exception as e:
        status["vergleiche"] = {"ok": False, "at": at, "error": f"{type(e).__name__}: {e}"}
    status["fotmob_players"] = {"ok": len(errors) <= max(2, len(due[:PLAYER_CAP]) // 20), "at": at,  # einzelne leere Profilseiten sind kein Ausfall
                                "error": "; ".join(errors[:5]) + (f" (+{len(errors) - 5})" if len(errors) > 5 else "") or None,
                                "note": f"{fresh} von {len(seen)} Profilen aktuell"}


_STARTED = [time.monotonic()]
_CLOCK: list[Callable[[], float]] = [time.monotonic]


def _over_budget() -> bool:
    return _CLOCK[0]() - _STARTED[0] > BUDGET_S


def run_update(out: Path, fetch: Fetcher, now: datetime, sleep: Callable[[float], None] = time.sleep,
               clock: Callable[[], float] = time.monotonic) -> dict:
    _CLOCK[0] = clock
    _STARTED[0] = clock()
    out = Path(out)
    at = now.isoformat(timespec="seconds")
    status: dict[str, dict] = {}
    first_request = [True]

    def get(url: str) -> str:
        if not first_request[0]:
            sleep(PAUSE_S)
        first_request[0] = False
        try:
            r = fetch(url)
        except Exception:  # einmal nachfassen, z. B. nach einer Zeitüberschreitung
            sleep(PAUSE_S * 3)
            r = fetch(url)
        if r.status != 200:
            raise RuntimeError(f"HTTP {r.status}")
        return r.text

    # --- OpenLigaDB: Spieltage (offene, frisch beendete und fehlende neu holen) ---
    matchdays: dict[int, list[dict]] = {}
    errors = []
    for md in range(1, 35):
        path = out / "matchdays" / f"{md}.json"
        old = _read(path)
        if old and old.get("season") != SEASON:
            old = None  # Datei einer anderen Saison
        if old and _settled(old["matches"], now):
            matchdays[md] = old["matches"]
            continue
        try:
            matchdays[md] = transform_matches(json.loads(get(matchday_url(SEASON, md))))
            _write(path, {"matchday": md, "season": SEASON, "matches": matchdays[md]})
        except Exception as e:  # alte Datei bleibt stehen
            errors.append(f"Spieltag {md}: {e}")
            matchdays[md] = old["matches"] if old else []
    all_matches = [m for ms in matchdays.values() for m in ms]
    old_season = _read(out / "season.json") or {}
    previous = old_season.get("current_matchday") if old_season.get("season") == SEASON else None
    current = current_matchday(matchdays, now, previous)

    try:
        rows = transform_table(json.loads(get(table_url(SEASON))), all_matches)
        _write(out / "table.json", {"updated_at": at, "rows": rows})
    except Exception as e:
        errors.append(f"Tabelle: {e}")
    status["openligadb"] = {"ok": not errors, "at": at, "error": "; ".join(errors) or None}

    _update_fotmob(out, get, matchdays, now, at, status)
    _update_players(out, get, now, at, status)

    if current is None:  # noch nie Spiele gesehen: nichts Falsches schreiben
        _write(out / "status" / "sources.json", status)
        return status

    _write(out / "season.json", {
        "season": SEASON, "current_matchday": current, "updated_at": at,
        "teams": {t.key: {"name": t.name, "short": t.short, "color": t.color, "crest": t.crest} for t in TEAMS},
    })

    # --- Ligainsider: Aufstellungen + Verlauf ---
    prev = _read(out / "lineups" / "current.json") or {}
    same_matchday = prev.get("matchday") == current and prev.get("season", SEASON) == SEASON
    prev_teams = prev.get("teams", {}) if same_matchday else {}
    teams_out: dict[str, dict] = {}
    events: list[dict] = []
    for t in TEAMS:
        key = f"ligainsider:{t.key}"
        try:
            page = get(t.li_url)
            lu = parse_lineup_page(page)
            if lu is None:
                raise RuntimeError(f"Keine Aufstellung auf der Seite: {diagnose(page)}")
            match = next((m for m in matchdays.get(current, []) if t.key in (m["home"], m["away"])), None)
            if not _fits(lu, t.key, match):
                raise RuntimeError(f"Aufstellung für ein anderes Spiel (gegen {lu.opponent})")
        except Exception as e:
            status[key] = {"ok": False, "at": at, "error": str(e)}
            if t.key in prev_teams:
                teams_out[t.key] = prev_teams[t.key]
            continue
        old = _lineup_from_dict(prev_teams[t.key]) if t.key in prev_teams else None
        events += diff_lineups(t.key, old, lu, at)
        teams_out[t.key] = {**asdict(lu), "fetched_at": at}
        status[key] = {"ok": True, "at": at, "error": None}

    _write(out / "lineups" / "current.json", {"season": SEASON, "matchday": current, "fetched_at": at, "teams": teams_out})
    if events:
        append_history(out / "lineups", current, events, season=SEASON)
    try:
        run_forecast(out, get, matchdays, current, teams_out, now, at, status)
    except Exception as e:  # Prognose darf den übrigen Lauf nicht kippen
        status["prognose"] = {"ok": False, "at": at, "error": f"{type(e).__name__}: {e}"}
    try:
        rows = (_read(out / "players.json") or {}).get("players", [])
        _write(out / "player_links.json", {"updated_at": at, **build_links(teams_out, rows)})
    except Exception as e:
        status["spieler_links"] = {"ok": False, "at": at, "error": f"{type(e).__name__}: {e}"}
    try:
        n = _update_scouting(out, matchdays, current, teams_out)
        status["scouting"] = {"ok": True, "at": at, "error": None, "note": f"{n} Gegner-Berichte"}
    except Exception as e:
        status["scouting"] = {"ok": False, "at": at, "error": f"{type(e).__name__}: {e}"}
    _write(out / "status" / "sources.json", status)
    return status


def _update_scouting(out: Path, matchdays: dict[int, list[dict]], current: int, lineups: dict) -> int:
    """Gegner-Bericht je Team aus allen gespeicherten Daten."""
    games = [m for ms in matchdays.values() for m in ms]
    fm_by_id = {}
    for m in games:
        fm = _read(out / "fotmob" / f"{m['id']}.json") if m.get("finished") else None
        if fm and fm.get("season") == SEASON:
            fm_by_id[m["id"]] = fm
    ts = _read(out / "teamstats.json") or {"metrics": [], "teams": {}}
    rows = (_read(out / "players.json") or {}).get("players", [])
    preds = (_read(out / "predictions" / f"{current}.json") or {}).get("matches", {})
    for t in TEAMS:
        nxt = next((m for m in sorted(games, key=lambda m: m.get("kickoff") or "9") if not m.get("finished") and t.key in (m["home"], m["away"])), None)
        info = None
        if nxt:
            p = preds.get(str(nxt["id"])) or {}
            info = {"id": nxt["id"], "home": nxt["home"], "away": nxt["away"], "kickoff": nxt.get("kickoff"),
                    "tip": p.get("tip"), "probs": p.get("probs")}
        rep = build_report(t.key, games, fm_by_id, ts, [r for r in rows if r.get("team") == t.key],
                           lambda pid: _read(out / "players" / f"{pid}.json"), lineups.get(t.key), info)
        _write(out / "scouting" / f"{t.key}.json", {**rep, "season": SEASON})
    return len(TEAMS)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Aktualisiert Spielplan, Tabelle und Aufstellungen.")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    status = run_update(args.out, lambda u: probe.http_fetch(u), datetime.now(timezone.utc), sleep=lambda s: time.sleep(s))
    for k, v in status.items():
        print(f"{'OK  ' if v['ok'] else 'FAIL'} {k:22} {v.get('note') or ''} {v['error'] or ''}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

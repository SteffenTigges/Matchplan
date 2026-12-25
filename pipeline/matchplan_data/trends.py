"""Was sich zuletzt verändert hat: letzte 3 Spiele gegen die übrige Saison (Spielaufbau, Grundordnung, Pressing, Angriffsseite)."""

from __future__ import annotations

from collections import Counter

RECENT = 3
MIN_BEFORE = 3  # so viele frühere Spiele braucht der Vergleich


def _n(v) -> float | None:
    if isinstance(v, dict):
        v = v.get("n")
    return float(v) if isinstance(v, (int, float)) else None


def _attempts(v) -> float | None:
    if isinstance(v, dict) and v.get("pct"):
        return v["n"] / (v["pct"] / 100)
    return None


def match_row(m: dict, fm: dict, team: str) -> dict:
    """Werte eines Spiels aus Sicht des Teams."""
    side = "home" if m["home"] == team else "away"
    i, j = (0, 1) if side == "home" else (1, 0)
    st = fm.get("stats") or {}

    def v(key: str, k: int) -> float | None:
        x = st.get(key)
        return _n(x[k]) if x else None

    keepers = [p for p in fm.get("players") or [] if p.get("team") == team and p.get("keeper") and p.get("passes_tot")]
    gk_pass = sum(p.get("passes_tot") or 0 for p in keepers)
    gk_long = sum(p.get("long_tot") or 0 for p in keepers)
    passes = v("passes", i)
    long_att = _attempts((st.get("long_balls_accurate") or [None, None])[i])
    own_half = v("own_half_passes", i)
    defacts = sum(x for x in (v("tackles", i), v("interceptions", i), v("fouls", i)) if x is not None)
    opp_own = v("own_half_passes", j)
    zones = ((fm.get("zones") or {}).get(side)) or None
    lu = (fm.get("lineups") or {}).get(side) or {}
    return {
        "md": fm.get("matchday") or m.get("matchday"), "opp": m["away"] if side == "home" else m["home"],
        "gk_long_share": gk_long / gk_pass if gk_pass else None,
        "gk_passes": gk_pass or None,
        "team_long_share": long_att / passes if long_att and passes else None,
        "own_half_share": own_half / passes if own_half is not None and passes else None,
        "press": opp_own / defacts if opp_own is not None and defacts else None,
        "zones": zones, "formation": lu.get("formation"),
    }


METRICS = [
    # key, Beschriftung, Schwelle, Text bei Anstieg, Text bei Rückgang
    ("gk_long_share", "Lange Bälle des Torwarts", 0.10, "Der Torwart schlägt zuletzt deutlich öfter lang.", "Spielt zuletzt mutiger flach von hinten heraus: der Torwart schlägt deutlich weniger lange Bälle."),
    ("team_long_share", "Anteil langer Bälle (Team)", 0.04, "Zuletzt mehr lange Bälle im Aufbau.", "Zuletzt weniger lange Bälle, mehr Kurzpassspiel."),
    ("own_half_share", "Pässe in der eigenen Hälfte", 0.06, "Zuletzt mehr Ballzirkulation in der eigenen Hälfte (geduldiger Aufbau).", "Zuletzt schneller in die gegnerische Hälfte."),
]


def _mean(xs: list[float | None]) -> float | None:
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def build_trends(rows: list[dict]) -> dict:
    rows = sorted(rows, key=lambda r: r["md"] or 0)
    recent, before = rows[-RECENT:], rows[:-RECENT]
    out = {"rows": [{k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items()} for r in rows], "items": [], "recent_md": [r["md"] for r in recent]}
    if len(recent) < RECENT or len(before) < MIN_BEFORE:
        out["note"] = "Noch zu wenige Spiele für einen Vergleich."
        return out
    for key, label, thr, up, down in METRICS:
        a, b = _mean([r[key] for r in before]), _mean([r[key] for r in recent])
        if a is None or b is None:
            continue
        item = {"key": key, "label": label, "before": round(a, 3), "after": round(b, 3), "fmt": "pct"}
        if abs(b - a) >= thr:
            item["text"] = up if b > a else down
        out["items"].append(item)
    # Pressing: Pässe, die der Gegner in seiner Hälfte pro eigener Defensivaktion spielen darf (relativer Vergleich)
    a, b = _mean([r["press"] for r in before]), _mean([r["press"] for r in recent])
    if a and b:
        item = {"key": "press", "label": "Gegnerische Pässe pro Defensivaktion", "before": round(a, 2), "after": round(b, 2), "fmt": "dec1"}
        if b <= a * 0.85:
            item["text"] = "Presst zuletzt deutlich intensiver: Der Gegner kommt in seiner Hälfte weniger zum Passen."
        elif b >= a * 1.15:
            item["text"] = "Presst zuletzt deutlich weniger: Der Gegner darf in seiner Hälfte länger passen."
        out["items"].append(item)
    # Angriffsseite
    zb = [r["zones"] for r in before if r["zones"]]
    zr = [r["zones"] for r in recent if r["zones"]]
    if zb and zr:
        za = {k: sum(z[k] for z in zb) / len(zb) for k in ("left", "center", "right")}
        zn = {k: sum(z[k] for z in zr) / len(zr) for k in ("left", "center", "right")}
        out["zones"] = {"before": {k: round(v, 1) for k, v in za.items()}, "after": {k: round(v, 1) for k, v in zn.items()}}
        k = max(zn, key=lambda x: zn[x] - za[x])
        if zn[k] - za[k] >= 8:
            out["items"].append({"key": "zones", "label": "Angriffsseite", "before": round(za[k] / 100, 3), "after": round(zn[k] / 100, 3), "fmt": "pct",
                                 "text": f"Greift zuletzt deutlich öfter {'über links' if k == 'left' else 'über rechts' if k == 'right' else 'durchs Zentrum'} an."})
    # Grundordnung
    fb = Counter(r["formation"] for r in before if r["formation"])
    fr = [r["formation"] for r in recent if r["formation"]]
    if fb and fr:
        usual = fb.most_common(1)[0][0]
        now = Counter(fr).most_common(1)[0][0]
        out["formation"] = {"before": usual, "recent": fr, "changed": now != usual and fr.count(now) >= 2}
        if out["formation"]["changed"]:
            out["items"].append({"key": "formation", "label": "Grundordnung", "before": usual, "after": now, "fmt": "text",
                                 "text": f"Hat die Grundordnung umgestellt: zuletzt {now} statt meist {usual}."})
    return out

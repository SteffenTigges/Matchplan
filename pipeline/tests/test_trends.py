import pytest

from matchplan_data.trends import build_trends, match_row


def fm(md, gk_tot, gk_long, formation="4-2-3-1", zones=None, long_n=30, long_pct=50, passes=400, own=180, opp_own=200, tk=15, ic=10, fo=10):
    return {"matchday": md, "players": [{"team": "KOE", "keeper": True, "passes_tot": gk_tot, "long_tot": gk_long}],
            "stats": {"passes": [passes, 400], "long_balls_accurate": [{"n": long_n, "pct": long_pct}, {"n": 20, "pct": 50}],
                      "own_half_passes": [own, opp_own], "tackles": [tk, 10], "interceptions": [ic, 10], "fouls": [fo, 10]},
            "zones": {"home": zones or {"left": 35, "center": 30, "right": 35}, "away": {"left": 33, "center": 34, "right": 33}},
            "lineups": {"home": {"formation": formation}, "away": {"formation": "4-4-2"}}}


M = {"home": "KOE", "away": "SVW"}


def test_match_row_values():
    r = match_row(M, fm(5, 20, 12), "KOE")
    assert r["gk_long_share"] == pytest.approx(0.6) and r["team_long_share"] == pytest.approx(60 / 400)
    assert r["own_half_share"] == pytest.approx(0.45) and r["press"] == pytest.approx(200 / 35) and r["formation"] == "4-2-3-1"


def test_detects_shorter_build_up_and_new_formation():
    rows = [match_row(M, fm(md, 20, 13), "KOE") for md in range(1, 8)]
    rows += [match_row(M, fm(md, 22, 6, formation="3-4-3", zones={"left": 50, "center": 25, "right": 25}), "KOE") for md in range(8, 11)]
    t = build_trends(rows)
    items = {i["key"]: i for i in t["items"]}
    assert items["gk_long_share"]["before"] == pytest.approx(0.65) and "flach" in items["gk_long_share"]["text"]
    assert items["formation"]["after"] == "3-4-3" and t["formation"]["changed"]
    assert "über links" in items["zones"]["text"]
    assert t["recent_md"] == [8, 9, 10]


def test_no_text_when_stable_and_too_few_games():
    rows = [match_row(M, fm(md, 20, 12), "KOE") for md in range(1, 8)]
    assert all("text" not in i for i in build_trends(rows)["items"])
    assert build_trends(rows[:4])["note"]


def test_pressing_more_intense():
    rows = [match_row(M, fm(md, 20, 12), "KOE") for md in range(1, 7)]
    rows += [match_row(M, fm(md, 20, 12, opp_own=140), "KOE") for md in range(7, 10)]
    items = {i["key"]: i for i in build_trends(rows)["items"]}
    assert "intensiver" in items["press"]["text"]

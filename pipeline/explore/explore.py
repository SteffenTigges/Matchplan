import json, re, sys
sys.path.insert(0, ".")
from matchplan_data.probe import http_fetch
from matchplan_data.fotmob import next_data


def find(obj, pat, path="", out=None, limit=25):
    out = [] if out is None else out
    if len(out) >= limit:
        return out
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{path}.{k}"
            if re.search(pat, k, re.I):
                out.append((p, json.dumps(v, ensure_ascii=False)[:300]))
            find(v, pat, p, out, limit)
    elif isinstance(obj, list):
        for i, v in enumerate(obj[:25]):
            find(v, pat, f"{path}[{i}]", out, limit)
    return out


for mid in (5881265,):
    nd = next_data(http_fetch(f"https://www.fotmob.com/match/{mid}").text)
    c = nd["props"]["pageProps"]["content"]
    print("content keys", list(c))
    print("lineup keys", list(c.get("lineup") or {}))
    lu = c["lineup"]["homeTeam"]
    print("team keys", list(lu))
    print("starter keys", json.dumps(lu["starters"][0], ensure_ascii=False)[:1500])
    for p, v in find(c, r"average|heat|passNetwork|network|positionMap|touchMap|avgPos", limit=20):
        print("  FOUND", p, v)
    ps = list(c["playerStats"].values())
    keeper = next(p for p in ps if p.get("isGoalkeeper"))
    out = next(p for p in ps if not p.get("isGoalkeeper"))
    for p in (keeper, out):
        print("PLAYER", p.get("name"), [(s.get("key"), (s.get("stat") or {}).get("value"), (s.get("stat") or {}).get("total")) for g in p.get("stats") or [] for s in (g.get("stats") or {}).values()])
    print("player keys", list(keeper))
for u in ("https://www.fotmob.com/api/data/matchDetails?matchId=5881265",):
    r = http_fetch(u)
    print(u, r.status, len(r.text))
    if r.status == 200:
        d = json.loads(r.text)
        for p, v in find(d, r"average|heat|passNetwork|network|avgPos", limit=10):
            print("  API FOUND", p, v)

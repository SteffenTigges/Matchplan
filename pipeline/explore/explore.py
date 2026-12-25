import json, sys
sys.path.insert(0, ".")
from matchplan_data.probe import http_fetch

sb = http_fetch("https://site.api.espn.com/apis/site/v2/sports/soccer/ger.1/scoreboard?dates=20261219-20261221")
print("scoreboard", sb.status, len(sb.text))
evs = json.loads(sb.text).get("events", []) if sb.status == 200 else []
print([(e["id"], e["name"]) for e in evs[:3]])
if evs:
    r = http_fetch(f"https://site.api.espn.com/apis/site/v2/sports/soccer/ger.1/summary?event={evs[0]['id']}")
    d = json.loads(r.text)
    print("summary keys", list(d))
    bs = d.get("boxscore", {})
    print("team stats", [(s.get("name"), s.get("displayValue")) for s in (bs.get("teams") or [{}])[0].get("statistics", [])][:40])
    ro = d.get("rosters") or []
    if ro:
        p = ro[0]["roster"][0]
        print("roster entry keys", list(p), json.dumps({k: p.get(k) for k in ("position", "formationPlace", "starter", "subbedIn", "subbedOut")})[:300])
        print("player stats", [(s.get("name"), s.get("value")) for s in p.get("stats", [])][:30])
        print("formation", ro[0].get("formation"))
    ke = d.get("keyEvents") or d.get("commentary") or []
    print("keyEvents", len(ke), json.dumps(ke[:2])[:600])
for u in ("https://www.espn.com/robots.txt", "https://site.api.espn.com/robots.txt"):
    r = http_fetch(u)
    print(u, r.status, r.text[:800])

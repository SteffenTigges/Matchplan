import json, sys
sys.path.insert(0, ".")
from matchplan_data.probe import http_fetch

for u in ("https://pub.fotmob.com/prod/db/api/heatmap/match/5881265",
          "https://www.fotmob.com/api/data/heatmap/match/5881265/heatmaps?heatmapUrl=https%3A%2F%2Fpub.fotmob.com%2Fprod%2Fdb%2Fapi%2Fheatmap%2Fmatch%2F5881265",
          "https://pub.fotmob.com/prod/db/api/passnetwork/match/5881265",
          "https://www.fotmob.com/api/data/passnetwork?matchId=5881265",
          "https://www.fotmob.com/api/data/matchPassNetwork?matchId=5881265",
          "https://pub.fotmob.com/prod/db/api/pass-network/match/5881265"):
    r = http_fetch(u)
    print("\n===", u, r.status, len(r.text), r.content_type)
    if r.status == 200:
        t = r.text
        try:
            d = json.loads(t)
            def shape(x, depth=0):
                if depth > 3: return "…"
                if isinstance(x, dict): return {k: shape(v, depth + 1) for k, v in list(x.items())[:12]}
                if isinstance(x, list): return [shape(x[0], depth + 1), f"len={len(x)}"] if x else []
                return type(x).__name__
            print(json.dumps(shape(d))[:1500])
            print(json.dumps(d)[:1500])
        except Exception:
            print(t[:600])

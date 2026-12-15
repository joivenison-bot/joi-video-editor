"""python tests/test_stats.py  - no network: HighLevel's replies are faked."""
import json, sys, tempfile
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import stats
now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
fail = set()
def fake(method, path, body=None):
    if any(f in path for f in fail): raise RuntimeError("HTTP 500 on x")
    if path.endswith("/accounts"): return {"accounts": [{"profileId": "p", "platform": "instagram"}]}
    if "/statistics" in path:
        return {"dayRange": ["Mon", "Tue"], "totals": {"posts": 2, "likes": 9, "followers": 3, "impressions": 100, "comments": 4},
                "postPerformance": {"impressions": [40, 60]}, "breakdowns": {"impressions": {"totalChange": "-41.18"}, "reach": {"total": 70}, "engagement": {"instagram": {"shares": 5}}}}
    if path.endswith("/posts/list"): return {"posts": [{"_id": "A", "status": "published", "publishedAt": now, "platform": "instagram", "previewLink": "https://www.instagram.com/reel/x/", "insights": {"like": 7, "comment": 2, "share": 0}}]}
    if path.endswith("/B"): return {"post": {"_id": "B", "status": "scheduled", "deleted": False}}
    if path.endswith("/C"): return {"post": {"_id": "C", "deleted": True, "publishedAt": now}}
    return {"post": {"_id": "D", "status": "published", "publishedAt": now, "previewLink": "javascript:x"}}
stats.call = fake
d = Path(tempfile.mkdtemp()); (d / "jobs").mkdir(); (d / "stats").mkdir()
for k in "ABC":
    (d / "jobs" / f"v{k}.json").write_text(json.dumps({"id": "v" + k, "data": {"videoId": "v" + k, "ghlPostId": k, "scriptTitle": "T" + k, "keyword": "BANK"}}))
run = lambda: (stats.main(["--data", str(d), "--out", str(d / "o.json")]), json.loads((d / "o.json").read_text()))
rc, o = run()
assert rc == 0 and list(o["posts"]) == ["A"], o
assert o["posts"]["A"] | {"publishedAt": 0} == {"likes": 7, "comments": 2, "shares": 0, "publishedAt": 0, "platform": "instagram", "link": "https://www.instagram.com/reel/x/", "title": "TA", "videoId": "vA", "keyword": "BANK", "scriptId": ""}, o
assert o["account"]["views"] == 100 and o["account"]["viewsChange"] == -41.18 and o["account"]["shares"] == 5 and o["account"]["reach"] == 70
o["posts"]["D"] = {"likes": 5, "publishedAt": o["updatedAt"], "title": "old"}; (d / "stats" / "social.json").write_text(json.dumps(o))
(d / "jobs" / "vA.json").unlink(); rc, o = run()
assert o["posts"]["A"]["title"] == "TA" and o["posts"]["D"]["likes"] == 5 and o["posts"]["D"]["link"] == "", o
fail.add("/statistics"); rc, o = run(); assert rc == 0 and o["account"]["views"] == 100 and o["errors"], o
fail.update({"posts", "accounts"}); assert stats.main(["--data", str(d), "--out", str(d / "o.json")]) == 2
print("STATS TESTS OK")

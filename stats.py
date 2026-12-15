#!/usr/bin/env python3
"""Read social stats from HighLevel (read-only) for the app's Stats tab.

    python stats.py --data DIR --out stats.json

DIR holds the app's documents as JSON files in DIR/jobs/ and DIR/stats/ (as ArtifactData "list" saves them).
Account totals: POST /social-media-posting/statistics.   Posts: POST .../posts/list and GET .../posts/{id}.
Only numbers HighLevel really returned are written; anything missing stays null. Exit 0 ok, 2 nothing could be read.
"""
from __future__ import annotations
import argparse, json, sys, time, urllib.error, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ghl_upload import BASE, DEFAULT_LOCATION, headers

KEEP_DAYS = 90
METRICS = {"likes": ("like", "likes"), "comments": ("comment", "comments"), "shares": ("share", "shares"),
           "views": ("view", "views", "plays", "impression", "impressions"), "reach": ("reach",), "saves": ("save", "saves", "saved")}


def call(method, path, body=None):
    req = urllib.request.Request(BASE + path, method=method, headers=headers(body is not None),
                                 data=json.dumps(body).encode() if body is not None else None)
    for attempt in (1, 2, 3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return (json.loads(r.read()) or {}).get("results") or {}
        except urllib.error.HTTPError as e:
            if attempt < 3 and (e.code == 429 or e.code >= 500):
                time.sleep(3 * attempt); continue
            raise RuntimeError(f"HTTP {e.code} on {path.split('?')[0]}") from None
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt < 3:
                time.sleep(3 * attempt); continue
            raise RuntimeError(f"no connection on {path.split('?')[0]}") from e


def num(x):
    if isinstance(x, bool) or x is None:
        return None
    try:
        return round(float(x), 2) if isinstance(x, str) or isinstance(x, float) and x % 1 else int(x)
    except (TypeError, ValueError):
        return None


def docs(folder: Path) -> dict:
    out = {}
    for f in sorted(folder.rglob("*.json")) if folder.is_dir() else []:
        try:
            d = json.loads(f.read_text("utf8"))
        except ValueError:
            continue
        for x in (d.get("docs") if isinstance(d, dict) and isinstance(d.get("docs"), list) else [d]):
            if isinstance(x, dict):
                data = x["data"] if isinstance(x.get("data"), dict) else x
                out[str(x.get("id") or f.stem)] = data
    return out


def ms(iso):
    try:
        return int(datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp() * 1000)
    except ValueError:
        return None


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def account(loc, platforms):
    r = call("POST", f"/social-media-posting/statistics?locationId={loc['id']}", {"profileIds": loc["profiles"], "platforms": platforms})
    b, t = r.get("breakdowns") or {}, r.get("totals") or {}
    eng = [v for v in (b.get("engagement") or {}).values() if isinstance(v, dict)]
    shares = [num(v.get("shares")) for v in eng if num(v.get("shares")) is not None]
    return {"views": num(t.get("impressions")), "reach": num((b.get("reach") or {}).get("total")), "likes": num(t.get("likes")),
            "comments": num(t.get("comments")), "shares": sum(shares) if shares else None, "followers": num(t.get("followers")),
            "posts": num(t.get("posts")), "viewsChange": num((b.get("impressions") or {}).get("totalChange")),
            "reachChange": num((b.get("reach") or {}).get("totalChange")),
            "days": [str(d)[:3] for d in r.get("dayRange") or []],
            "viewsByDay": [num(x) or 0 for x in (r.get("postPerformance") or {}).get("impressions") or []], "platforms": platforms}


def post_row(p, job, old):
    ins = p.get("insights") if isinstance(p.get("insights"), dict) else {}
    row = dict(old or {})
    for k, names in METRICS.items():
        v = next((num(ins[n]) for n in names if num(ins.get(n)) is not None), None)
        if v is not None:
            row[k] = v
    link = str(p.get("previewLink") or "")
    when = ms(p.get("publishedAt")) or row.get("publishedAt")
    text = " ".join(str(p.get("summary") or "").split())
    row.update(publishedAt=when, platform=str(p.get("platform") or row.get("platform") or "")[:20],
               link=link if link.startswith("https://") else row.get("link", ""),
               title=str((job or {}).get("scriptTitle") or row.get("title") or text[:80] or "Post")[:120])
    if job:
        row.update(videoId=str(job.get("videoId") or ""), keyword=str(job.get("keyword") or "")[:20], scriptId=str(job.get("scriptId") or "")[:80])
    return row


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, type=Path); ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--location", default=DEFAULT_LOCATION)
    a = ap.parse_args(argv)
    now = datetime.now(timezone.utc)
    old = docs(a.data / "stats").get("social") or {}
    jobs = {str(j["ghlPostId"]): j for j in docs(a.data / "jobs").values() if j.get("ghlPostId")}
    before = old.get("posts") if isinstance(old.get("posts"), dict) else {}
    out = {"updatedAt": int(now.timestamp() * 1000), "account": old.get("account"), "accountAt": old.get("accountAt"), "posts": {}, "errors": []}
    good = 0
    try:
        acc = [x for x in call("GET", f"/social-media-posting/{a.location}/accounts").get("accounts") or [] if not x.get("deleted")]
        if any(x.get("isExpired") for x in acc):
            out["errors"].append("A social account needs to be reconnected in HighLevel.")
        live = [x for x in acc if x.get("profileId") and not x.get("isExpired")]
        if not live:
            raise RuntimeError("no connected social account in HighLevel")
        out["account"] = account({"id": a.location, "profiles": [x["profileId"] for x in live]}, sorted({x["platform"] for x in live}))
        out["accountAt"] = out["updatedAt"]; good += 1
    except RuntimeError as e:
        out["errors"].append(f"Account numbers: {e}")
    found, gone = {}, set()
    try:
        skip = 0
        while skip < 1000:
            page = call("POST", f"/social-media-posting/{a.location}/posts/list",
                        {"type": "published", "skip": str(skip), "limit": "50", "includeUsers": "false",
                         "fromDate": iso(now - timedelta(days=KEEP_DAYS)), "toDate": iso(now + timedelta(days=1))}).get("posts") or []
            found.update({str(p.get("_id") or p.get("id")): p for p in page if p.get("_id") or p.get("id")})
            skip += 50
            if len(page) < 50:
                break
        good += 1
    except RuntimeError as e:
        out["errors"].append(f"Post list: {e}")
    for pid in sorted((set(jobs) | set(before)) - set(found)):
        try:
            r = call("GET", f"/social-media-posting/{a.location}/posts/{pid}")
            p = r.get("post") or r
            if p.get("deleted"):
                gone.add(pid)
            else:
                found[pid] = p
        except RuntimeError as e:
            if "HTTP 404" in str(e):
                gone.add(pid)
            else:
                out["errors"].append(f"One post: {e}")
    cut = int((now - timedelta(days=KEEP_DAYS)).timestamp() * 1000)
    for pid in set(found) | set(before):
        if pid in gone:
            continue
        p = found.get(pid)
        if p is not None and not p.get("publishedAt") and str(p.get("status")) != "published":
            continue  # still a draft or waiting for its time
        row = post_row(p, jobs.get(pid), before.get(pid)) if p is not None else before[pid]
        if (row.get("publishedAt") or 0) >= cut:
            out["posts"][pid] = row
    out["errors"] = list(dict.fromkeys(out["errors"]))[:5]
    if not good:
        print("stats: nothing could be read:", "; ".join(out["errors"])); return 2
    a.out.write_text(json.dumps(out, ensure_ascii=False), "utf8")
    n = out["account"] or {}
    print(f"stats: account views {n.get('views')}, likes {n.get('likes')}; app posts {len(out['posts'])}; errors {out['errors']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

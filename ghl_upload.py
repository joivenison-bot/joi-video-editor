#!/usr/bin/env python3
"""Upload the edited reel to HighLevel (GHL) Media and create the Social Planner post (REST, API v2).

    python ghl_upload.py --job job.json --out out/            # real run
    python ghl_upload.py --job job.json --out out/ --dry-run  # print the requests, send nothing

Auth: header "Authorization: Bearer $GHL_TOKEN" when GHL_TOKEN is set. When it is not set, the requests are
sent WITHOUT an Authorization header so a Claude Code cloud "network secret" for services.leadconnectorhq.com
can inject it (the VM never sees the key).

Endpoints (checked 2026-12-11 against GoHighLevel/highlevel-api-docs OpenAPI, apps/medias.json and
apps/social-media-posting.json; header Version: 2021-07-28):
  POST /medias/upload-file                      multipart: file, name  (direct file max 25 MB) -> {fileId, url}
  GET  /social-media-posting/{loc}/accounts     -> results.accounts[] {id, platform, name, isExpired}
  GET  /users/?locationId={loc}                 -> users[] (only if no user id given; needs users.readonly)
  POST /social-media-posting/{loc}/posts        body: accountIds[], summary, media[{url,type,thumbnail}],
                                                type (post|story|reel), status (draft|scheduled),
                                                scheduleDate (ISO), userId (required)
Writes out/ghl_result.json. Exit 0 ok, 2 failed (prints what to do with the HighLevel connector instead).
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

BASE = "https://services.leadconnectorhq.com"
VERSION = "2021-07-28"
DEFAULT_LOCATION = "60bE92irzl7OdsOALlIJ"  # Joi Hunt - See You At The Bank
FILE_LIMIT = 25_000_000
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0 Safari/537.36")


def headers(json_body=False):
    h = {"Version": VERSION, "Accept": "application/json", "User-Agent": UA}
    tok = os.environ.get("GHL_TOKEN", "").strip()
    if tok:
        h["Authorization"] = f"Bearer {tok}"
    if json_body:
        h["Content-Type"] = "application/json"
    return h


def schedule_iso(post_time: str | None) -> str | None:
    """'2026-12-14T09:00' (America/New_York) or any ISO with offset -> UTC ISO 'YYYY-MM-DDTHH:MM:SS.000Z'."""
    if not post_time:
        return None
    s = str(post_time).strip().replace("Z", "+00:00")
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        from zoneinfo import ZoneInfo
        dt = dt.replace(tzinfo=ZoneInfo("America/New_York"))
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def build_summary(job: dict) -> str:
    cap = str(job.get("caption") or "").strip()
    tags = job.get("hashtags") or []
    if isinstance(tags, str):
        tags = tags.split()
    tags = [t if t.startswith("#") else f"#{t}" for t in tags if t]
    missing = [t for t in tags if t.lower() not in cap.lower()]
    return cap + ("\n\n" + " ".join(missing) if missing else "")


def pick_video(out: Path) -> Path:
    full, small = out / "edited.mp4", out / "edited_24mb.mp4"
    if full.exists() and full.stat().st_size <= FILE_LIMIT:
        return full
    if small.exists():
        return small
    raise FileNotFoundError(f"no edited video under 25 MB in {out}")


def connector_fallback(out: Path, reason: str):
    small = out / "edited_24mb.mp4"
    print("\n=== GHL REST upload FAILED ===")
    print(f"Reason: {reason}")
    print("Fallback: use the HighLevel connector instead:")
    print(f"  1. Upload {small} (<= 24 MB, fits the connector's 25 MB limit) to the location's Media library.")
    print("  2. Create the Social Planner post with the returned media URL, the job's caption, accounts, "
          "type, status and schedule (same fields as above).")
    print("  If the error is 401/403: the GHL token / network secret is missing or lacks scopes "
          "(medias.write, socialplanner/post.write, socialplanner/account.readonly, users.readonly).")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--job", required=True)
    ap.add_argument("--out", required=True, help="edit.py output folder")
    ap.add_argument("--location", default=os.environ.get("GHL_LOCATION_ID", DEFAULT_LOCATION))
    ap.add_argument("--user-id", default=os.environ.get("GHL_USER_ID"))
    ap.add_argument("--post-type", default=os.environ.get("GHL_POST_TYPE", "reel"), choices=["post", "reel", "story"])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true", help="post again even if ghl_result.json has a postId")
    a = ap.parse_args(argv)

    out = Path(a.out)
    job = json.loads(Path(a.job).read_text(encoding="utf-8"))
    if isinstance(job.get("job"), dict):
        job = job["job"]
    res_path = out / "ghl_result.json"
    prev = json.loads(res_path.read_text()) if res_path.exists() else {}
    if prev.get("postId") and not a.force and not a.dry_run:
        print(json.dumps({"ok": True, "skipped": "post already created", **prev}, indent=2))
        return 0

    loc = a.location
    video = pick_video(out)
    cover = out / "cover.jpg"
    mode = str(job.get("postMode") or "draft").lower()
    status = "scheduled" if mode == "scheduled" else "draft"
    when = schedule_iso(job.get("postTimeET") or job.get("postTime"))
    platforms = [p.lower() for p in (job.get("platforms") or ["instagram"])]
    user_id = a.user_id or job.get("ghlUserId")
    summary = build_summary(job)
    plan = {
        "location": loc, "video": str(video), "video_bytes": video.stat().st_size,
        "cover": str(cover) if cover.exists() else None, "platforms": platforms, "status": status,
        "scheduleDate": when, "type": a.post_type, "userId": user_id or "(looked up via GET /users/)",
        "summary": summary, "auth": "GHL_TOKEN env" if os.environ.get("GHL_TOKEN") else "network secret (no header)",
    }
    if status == "scheduled" and not when:
        print("postMode is scheduled but postTimeET is missing: creating a draft instead")
        status = plan["status"] = "draft"

    if a.dry_run:
        print("DRY RUN - nothing is sent. Requests that a real run makes:")
        print(f"1. POST {BASE}/medias/upload-file  multipart file={video.name} ({plan['video_bytes']} bytes), "
              f"name={job.get('videoId', 'reel')}-{video.name}")
        if plan["cover"]:
            print(f"2. POST {BASE}/medias/upload-file  multipart file=cover.jpg")
        print(f"3. GET  {BASE}/social-media-posting/{loc}/accounts  -> keep platforms {platforms}, not expired")
        if not user_id:
            print(f"4. GET  {BASE}/users/?locationId={loc}  -> first user (prefers a name containing 'Joi')")
        body = {"accountIds": ["<from step 3>"], "summary": summary,
                "media": [{"url": "<url from step 1>", "type": "video/mp4", "thumbnail": "<url from step 2>"}],
                "type": a.post_type, "status": status, "userId": user_id or "<from step 4>"}
        if when:
            body["scheduleDate"] = when
        print(f"5. POST {BASE}/social-media-posting/{loc}/posts")
        print(json.dumps(body, indent=2, ensure_ascii=False))
        print(json.dumps({"dry_run": True, **plan}, indent=2, ensure_ascii=False))
        return 0

    import requests  # imported here so --dry-run works without it

    step = "upload video"
    try:
        def upload(path: Path) -> dict:
            mt = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            with path.open("rb") as fh:
                r = requests.post(f"{BASE}/medias/upload-file", headers=headers(),
                                  files={"file": (path.name, fh, mt)},
                                  data={"name": f"{job.get('videoId', 'reel')}-{path.name}"}, timeout=600)
            if r.status_code >= 300:
                raise RuntimeError(f"upload {path.name}: HTTP {r.status_code} {r.text[:300]}")
            d = r.json()
            if not d.get("url"):
                raise RuntimeError(f"upload {path.name}: no url in response {str(d)[:300]}")
            return d

        vid = upload(video)
        print(f"uploaded video -> {vid['url']}")
        thumb = None
        if cover.exists():
            step = "upload cover"
            try:
                thumb = upload(cover)["url"]
            except Exception as e:  # cover is optional
                print(f"cover upload failed (continuing without thumbnail): {e}")

        step = "get accounts"
        r = requests.get(f"{BASE}/social-media-posting/{loc}/accounts", headers=headers(), timeout=60)
        if r.status_code >= 300:
            raise RuntimeError(f"accounts: HTTP {r.status_code} {r.text[:300]}")
        accs = (r.json().get("results") or {}).get("accounts") or []
        acc_ids = [x["id"] for x in accs if str(x.get("platform", "")).lower() in platforms and not x.get("isExpired")]
        if not acc_ids:
            raise RuntimeError(f"no connected, unexpired account for {platforms} "
                               f"(found: {[(x.get('platform'), x.get('name')) for x in accs]})")

        if not user_id:
            step = "find user"
            r = requests.get(f"{BASE}/users/", params={"locationId": loc}, headers=headers(), timeout=60)
            if r.status_code >= 300:
                raise RuntimeError(f"users lookup: HTTP {r.status_code} {r.text[:200]} - set GHL_USER_ID instead")
            users = r.json().get("users") or []
            if not users:
                raise RuntimeError("no users returned - set GHL_USER_ID")
            pick = next((u for u in users if "joi" in (str(u.get("name")) + str(u.get("firstName"))).lower()),
                        users[0])
            user_id = pick["id"]

        step = "create post"
        body = {"accountIds": acc_ids, "summary": summary,
                "media": [{"url": vid["url"], "type": "video/mp4", **({"thumbnail": thumb} if thumb else {})}],
                "type": a.post_type, "status": status, "userId": user_id}
        if when:
            body["scheduleDate"] = when
        r = requests.post(f"{BASE}/social-media-posting/{loc}/posts", headers=headers(True), json=body, timeout=120)
        if r.status_code >= 300:
            raise RuntimeError(f"create post: HTTP {r.status_code} {r.text[:400]}")
        post = ((r.json().get("results") or {}).get("post") or {})
        result = {"ok": True, "postId": post.get("_id") or post.get("id"), "postStatus": post.get("status", status),
                  "scheduledFor": when, "editedUrl": vid["url"], "mediaFileId": vid.get("fileId"),
                  "coverUrl": thumb, "accountIds": acc_ids, "type": a.post_type,
                  "uploadedFile": video.name}
        res_path.write_text(json.dumps(result, indent=2))
        print(json.dumps(result, indent=2))
        return 0
    except Exception as e:
        err = {"ok": False, "failed_step": step, "error": str(e)[:600]}
        res_path.write_text(json.dumps(err, indent=2))
        print(json.dumps(err, indent=2))
        connector_fallback(out, f"{step}: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())

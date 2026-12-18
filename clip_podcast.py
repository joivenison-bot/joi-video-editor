#!/usr/bin/env python3
"""Podcast / webinar -> vertical reels in the profile's style. Claude picks the moments, this code checks and renders.

    python clip_podcast.py check  --ep ep/                      # checks ep/clips.json against ep/transcript.json
    python clip_podcast.py render --ep ep/ --in ep/raw.mp4 --clip 1   # -> ep/reel-01/{edited.mp4,cover.jpg,job.json,...}

clips.json = {"clips": [{"from": 12, "to": 19, "title": "...", "hookText": "...", "caption": "...", "keyword": "BANK",
                         "why": "..."}]}      (from / to = sentence numbers in outline.txt, both included)
Each reel goes through edit.py unchanged, so captions, hook box, cuts, voice and loudness match her daily reels.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

from common import Log, ffmpeg, probe, write_json
from cut import plan_cuts
from longform import UserError, clock, fix_text, load_profile

PROMISE = re.compile(r"guarantee|risk[- ]free|get rich|(make|earn|get|receive)\s+(you\s+)?\$\s?\d|\$\s?\d[\d,.]*k?\s+"
                     r"(in|within|per|a|every)\s+(\d+\s+)?(day|week|month)|(instant|overnight)\s+(approval|money|funding)", re.I)
WEAK_START = {"and", "but", "so", "because", "or", "which", "also", "then", "um", "uh", "well", "yeah", "right", "okay"}


def words_of(tr: dict, c: dict) -> list[dict]:
    S = tr["sentences"]
    return tr["words"][S[c["from"]]["w0"]:S[c["to"]]["w1"] + 1]


def check_clip(c: dict, tr: dict, prof: dict) -> tuple[list[str], list[str]]:
    """(errors, warnings) for one clip."""
    R, S, err, warn = prof["reels"], tr["sentences"], [], []
    a, b = c.get("from"), c.get("to")
    if type(a) is not int or type(b) is not int or not 0 <= a <= b < len(S):
        return [f"from/to must be sentence numbers 0-{len(S) - 1}, from <= to"], []
    ws = words_of(tr, c)
    c["seconds"] = sec = round(plan_cuts(ws, tr["duration"])["out_duration"], 1)
    if not R["min_s"] <= sec <= R["max_s"]:
        err.append(f"about {sec:.0f} s after cutting pauses, must be {R['min_s']}-{R['max_s']} s")
    elif sec * 0.85 < R["min_s"]:      # pauses inside words are only found later: the final cut is up to 15 % shorter
        err.append(f"about {sec:.0f} s now, likely {sec * 0.85:.0f} s when finished, must be {R['min_s']}-{R['max_s']} s: add a sentence")
    if not S[b]["end"]:
        err.append(f"sentence {b} does not end with . ? or !, so the reel would stop mid-thought")
    if a and not S[a - 1]["end"] and S[a]["s"] - S[a - 1]["e"] < 0.5:
        err.append(f"sentence {a} starts in the middle of a sentence")
    if re.sub(r"\W", "", ws[0]["w"].lower()) in WEAK_START:
        warn.append(f'starts with "{ws[0]["w"]}": a stronger first line is better')
    hook = str(c.get("hookText") or "").strip()
    n = len(re.findall(r"[\w$%'’&+-]*\w[\w$%'’&+-]*", hook))
    if not 1 <= n <= R["hook_words"]:
        err.append(f"hookText has {n} words, must be 1-{R['hook_words']}")
    cap, key = str(c.get("caption") or "").strip(), str(c.get("keyword") or "").strip()
    if key not in R["keywords"]:
        err.append(f"keyword must be one of {R['keywords']}")
    ctas = re.findall(r"comment\W+(\w+)", cap, re.I)
    if [x.upper() for x in ctas] != [key]:
        err.append(f'caption needs exactly one Comment "{key}" line')
    if len(cap) > 2200:
        err.append("caption is over 2,200 characters")
    if len(re.findall(r"#\w+", cap)) > 5:
        err.append("more than 5 hashtags")
    if PROMISE.search(hook + "\n" + cap):
        err.append("hook or caption sounds like a money promise")
    if not str(c.get("title") or "").strip():
        err.append("title is missing")
    return err, warn


def unheard(c: dict, tr: dict, wav: Path) -> list[str]:
    """Places inside a clip with a voice-loud sound but no word: the editor would cut that part out."""
    import wave

    import numpy as np
    ws, out = words_of(tr, c), []
    with wave.open(str(wav), "rb") as f:
        def level(a, b):
            f.setpos(max(0, min(f.getnframes(), int(a * 16000))))
            x = np.frombuffer(f.readframes(int((b - a) * 16000)), np.int16).astype(float)
            x = x[:len(x) // 320 * 320].reshape(-1, 320)
            return 20 * np.log10(x.std(1) + 1) if len(x) else np.zeros(1)
        loud = float(np.percentile(level(ws[0]["s"], ws[-1]["e"]), 80)) - 12
        for x, y in zip(ws, ws[1:]):
            if y["s"] - x["e"] > 1.2 and (level(x["e"] + 0.2, y["s"] - 0.1) > loud).sum() * 0.02 > 0.6:
                out.append(f"sound without words at {clock(x['e'])}-{clock(y['s'])} will be cut out: if it matters, pick other sentences")
    return out


def check(data: dict, tr: dict, prof: dict, limit: int | None = None, wav: Path | None = None) -> dict:
    clips = data.get("clips") or []
    rep, ok = [], True
    limit = min(limit or prof["reels"]["count"], prof["reels"]["max"])
    if not clips:
        return {"ok": False, "error": "no clips", "clips": []}
    if len(clips) > limit:
        return {"ok": False, "error": f"{len(clips)} clips, at most {limit}", "clips": []}
    for i, c in enumerate(clips):
        err, warn = check_clip(c, tr, prof)
        for j, d in enumerate(clips[:i]):
            if all(type(x.get(k)) is int for x in (c, d) for k in ("from", "to")):
                if c["from"] <= d["to"] and d["from"] <= c["to"]:
                    err.append(f"overlaps clip {j + 1}")
            if str(c.get("hookText")).lower() == str(d.get("hookText")).lower():
                err.append(f"same hook as clip {j + 1}")
        if wav and wav.exists() and not err:
            warn += unheard(c, tr, wav)
        ok = ok and not err
        rep.append({"clip": i + 1, "seconds": c.get("seconds"), "errors": err, "warnings": warn})
    return {"ok": ok, "clips": rep}


def window(tr: dict, c: dict) -> tuple[float, float]:
    """Source window: a little air around the clip, never into the words before or after it."""
    S, W = tr["sentences"], tr["words"]
    w0, w1 = S[c["from"]]["w0"], S[c["to"]]["w1"]
    lo = W[w0 - 1]["e"] if w0 else 0.0
    hi = W[w1 + 1]["s"] if w1 + 1 < len(W) else tr["duration"]
    a = max(W[w0]["s"] - 0.35, (lo + W[w0]["s"]) / 2 if lo > W[w0]["s"] - 0.7 else lo, 0.0)
    b = min(W[w1]["e"] + 1.3, (hi + W[w1]["e"]) / 2 if hi < W[w1]["e"] + 0.5 else hi - 0.15, tr["duration"])
    return round(min(a, W[w0]["s"]), 3), round(max(b, W[w1]["e"] + 0.02), 3)


def clip_transcript(tr: dict, c: dict, a: float, b: float) -> dict:
    """The clip's own words on the clip's clock: nothing from a neighbouring sentence can slip into the captions."""
    ws = [{**w, "s": round(max(0.0, w["s"] - a), 3), "e": round(min(b, w["e"]) - a, 3)} for w in words_of(tr, c)]
    return {"mode": "whisper", "model": tr.get("model"), "words": ws}


def realign(heard: list[dict], want: list[dict], near: float = 0.8) -> tuple[list[dict], float]:
    """The chosen words, with better times and spelling from a second listen. Returns (words, share confirmed).
    A chosen word is never lost: what the second listen missed keeps its first time (or its sound would be cut)."""
    n = lambda w: re.sub(r"\W", "", w["w"].lower())
    pairs, j = [], 0
    for i, w in enumerate(want):
        hit = [k for k in range(j, len(heard)) if abs(heard[k]["s"] - w["s"]) <= near and n(heard[k]) == n(w)]
        if hit:
            k = min(hit, key=lambda k: abs(heard[k]["s"] - w["s"]))
            pairs.append((i, k))
            j = k + 1
    out, i0, j0 = [], 0, 0
    for i, j in pairs + [(len(want), len(heard))]:
        a, b = want[i0:i], heard[j0:j]
        inside = i0 > 0 and i < len(want)            # words outside the clip's ends belong to other sentences
        same = a and b and 0.6 * len(a) <= len(b) <= 1.6 * len(a) and abs(b[0]["s"] - a[0]["s"]) <= near
        out += b if (same and (inside or len(a) == len(b))) or (inside and not a and len(b) <= 3) else a
        if i < len(want):
            out.append(heard[j])
        i0, j0 = i + 1, j + 1
    out = [dict(w) for w in out]
    for x, y in zip(out, out[1:]):                   # times must keep rising
        y["s"] = max(y["s"], x["s"] + 0.02)
        x["e"] = max(x["s"] + 0.02, min(x["e"], y["s"]))
    if out:
        out[-1]["e"] = max(out[-1]["e"], out[-1]["s"] + 0.05)
    return out, len(pairs) / max(1, len(want))


def job_for(c: dict, k: int, ep: dict, prof: dict) -> dict:
    """The card is public, and a Drive file id opens the whole episode: so only a one-way code of the id goes in."""
    R = prof["reels"]
    code = hashlib.sha256(str(ep["id"]).encode()).hexdigest()[:16]
    return {"videoId": f"pod-{code}-{k:02d}", "source": "podcast", "clipNo": k, "clipStart": c["start"], "clipEnd": c["end"],
            "scriptTitle": c["title"], "hookText": c["hookText"], "template": R["template"], "caption": c["caption"],
            "keyword": c["keyword"], "hashtags": [], "platforms": R["platforms"], "postMode": R["post_mode"]}


def render(ep_dir: Path, src: str, k: int, prof: dict, log: Log, preset=None) -> dict:
    tr = json.loads((ep_dir / "transcript.json").read_text(encoding="utf-8"))
    data = json.loads((ep_dir / "clips.json").read_text(encoding="utf-8"))
    epf = ep_dir / "episode.json"
    ep = json.loads(epf.read_text(encoding="utf-8")) if epf.exists() else {"id": "test"}
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", str(ep.get("id", ""))):
        raise UserError("bad episode id")
    rep = check(data, tr, prof, prof["reels"]["max"])
    if not 1 <= k <= len(data["clips"]):
        raise UserError(f"there is no clip {k}")
    if not rep["ok"] and (not rep["clips"] or rep["clips"][k - 1]["errors"]):
        raise UserError(f"clip {k} did not pass the check: {rep}")
    c, out = data["clips"][k - 1], ep_dir / f"reel-{k:02d}"
    if (out / "reel.json").exists():
        log(f"reel {k} is already finished")
        return json.loads((out / "reel.json").read_text(encoding="utf-8"))
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    a, b = window(tr, c)
    c["start"], c["end"] = a, b
    raw, tall = out / "clip_raw.mp4", out / "clip_tall.mp4"
    with log.step("cut clip"):
        ffmpeg(["-ss", f"{a:.3f}", "-i", src, "-t", f"{b - a:.3f}", "-map", "0:v:0", "-map", "0:a:0", "-c:v", "libx264",
                "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p", "-r", "30", "-c:a", "aac", "-b:a", "256k",
                "-ar", "48000", "-af", "aresample=async=1:first_pts=0", raw])
        info = probe(raw)
    follow = {"mode": "keep"}
    if info["width"] > info["height"]:
        with log.step("follow the speaker"):
            import speaker
            try:
                follow = speaker.plan(raw, info, log)
                if follow["mode"] == "follow":
                    speaker.render(raw, info, follow, tall)
            except Exception as e:  # noqa: BLE001 - fall back to the whole picture with blurred edges
                log.note(f"speaker crop failed ({type(e).__name__}: {str(e)[:200]}), whole picture kept")
                follow = {"mode": "keep"}
    use = tall if follow["mode"] == "follow" else raw
    words = clip_transcript(tr, c, a, b)
    with log.step("caption times"):
        from transcribe import transcribe
        (out / "work").mkdir(exist_ok=True)
        job = job_for(c, k, ep, prof)
        best = transcribe(str(use), {"hookText": c["hookText"]}, out / "work", b - a, log, force_mode="auto")
        if best["mode"] == "whisper":
            got, share = realign(best["words"], words["words"])
            words = {**best, "words": got}
            log(f"second listen confirmed {share:.0%} of the words")
            if share < 0.7:
                log.note(f"second listen confirmed only {share:.0%} of the words: check this reel's captions")
        for w in words["words"]:
            w["w"] = fix_text(w["w"], prof)
    write_json(out / "job.json", job)
    write_json(out / "clip_transcript.json", words)
    import edit
    rc = edit.main(["--job", str(out / "job.json"), "--in", str(use), "--out", str(out), "--widgets", "off",
                    "--transcript", str(out / "clip_transcript.json")] + (["--preset", preset] if preset else []))
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    if rc or not res.get("ok"):
        raise RuntimeError(f"edit.py failed at {res.get('failed_step')}: {res.get('error')}")
    rec = {"ok": True, "clip": k, "videoId": job["videoId"], "seconds": res["duration_out"],
           "captionsMode": res["captions_mode"], "people": follow.get("people", 0), "framing": follow["mode"],
           "camera_moves": max(0, len(follow.get("segments", [])) - 1), "lufs": res.get("loudness_lufs"),
           "small_mb": round(res["edited_24mb"]["bytes"] / 1e6, 1), "notes": log.notes + res["notes"]}
    if not prof["reels"]["min_s"] <= rec["seconds"] <= prof["reels"]["max_s"]:
        rec["notes"].append(f"reel is {rec['seconds']:.0f} s, outside {prof['reels']['min_s']}-{prof['reels']['max_s']} s")
    write_json(out / "reel.json", rec)
    for f in (raw, tall):
        f.unlink(missing_ok=True)
    shutil.rmtree(out / "work", ignore_errors=True)
    return rec


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["check", "render"])
    ap.add_argument("--ep", required=True, help="episode folder")
    ap.add_argument("--in", dest="src")
    ap.add_argument("--clip", type=int)
    ap.add_argument("--max", type=int, help="most reels for this episode (default from the profile)")
    ap.add_argument("--profile", default="joi")
    ap.add_argument("--preset")
    a = ap.parse_args(argv)
    try:
        prof, ep = load_profile(a.profile), Path(a.ep).resolve()
        if a.cmd == "check":
            tr = json.loads((ep / "transcript.json").read_text(encoding="utf-8"))
            rep = check(json.loads((ep / "clips.json").read_text(encoding="utf-8")), tr, prof, a.max, ep / "speech16k.wav")
            print(json.dumps(rep, indent=1, ensure_ascii=False))
            return 0 if rep["ok"] else 1
        print(json.dumps(render(ep, str(Path(a.src).resolve()), a.clip, prof, Log(), a.preset), indent=1))
        return 0
    except Exception as e:  # noqa: BLE001
        print(json.dumps({"ok": False, "error": str(e)[:800], "user_error": isinstance(e, UserError)}))
        return 1


if __name__ == "__main__":
    sys.exit(main())

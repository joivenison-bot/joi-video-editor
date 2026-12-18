#!/usr/bin/env python3
"""Long video -> edited 16:9 YouTube video + captions (.srt) + title, description, chapters + thumbnail.

    python edit_longform.py check  --ep ep/                       # checks ep/meta.json
    python edit_longform.py render --ep ep/ --in ep/raw.mp4       # resumable: exit 3 = run the same command again

meta.json = {"title": "...", "description": "...", "tags": [...], "thumbText": "...",
             "chapters": [{"sentence": 0, "title": "..."}], "drop": [[41, 43]]}     (sentence numbers in outline.txt;
             "drop" = false starts or off-camera talk to remove, optional)
Gentle on purpose: only real silence longer than max_pause is shortened, plus "um / uh" and repeated words.
Nothing is published: the files are for Joi to download and upload herself.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
import wave
from pathlib import Path

import numpy as np

import cut
from common import FONTS_DIR, FPS, ROOT, Log, ffmpeg, probe, write_json
from longform import AGAIN, UserError, clock, fix_text, load_profile, quiet_point

SR = 48000
VW, VH = 1920, 1080
PART_S = 60.0         # seconds of finished video per render part
VOICE_S = 210.0       # seconds per voice clean-up part (memory)


# ------------------------------------------------------------------ checks
def drop_set(meta: dict, n: int) -> set[int]:
    return {i for a, b in meta.get("drop") or [] for i in range(a, b + 1) if 0 <= i < n}


def check_meta(meta: dict, tr: dict) -> list[str]:
    S, err = tr["sentences"], []
    title = str(meta.get("title") or "").strip()
    if not 1 <= len(title) <= 70:
        err.append(f"title has {len(title)} characters, must be 1-70")
    if re.search(r"[<>]", title + str(meta.get("description") or "")):
        err.append("YouTube does not allow < or > in the title or description")
    if not 50 <= len(str(meta.get("description") or "")) <= 4000:
        err.append("description must be 50-4,000 characters")
    if len(", ".join(map(str, meta.get("tags") or []))) > 480:
        err.append("tags are over 480 characters together")
    if not 1 <= len(str(meta.get("thumbText") or "").split()) <= 5:
        err.append("thumbText must be 1-5 words")
    from clip_podcast import PROMISE
    if PROMISE.search(" ".join(str(meta.get(k) or "") for k in ("title", "description", "thumbText"))):
        err.append("the text sounds like a money promise")
    try:
        drops = drop_set(meta, len(S))
        bad = [d for d in meta.get("drop") or [] if not 0 <= d[0] <= d[1] < len(S)]
    except (TypeError, ValueError, IndexError):
        return err + ["drop must be a list of [first, last] sentence numbers"]
    if bad:
        err.append(f"drop ranges outside the video: {bad}")
    lost = sum(S[i]["e"] - S[i]["s"] for i in drops)
    if lost > 0.15 * tr["duration"]:
        err.append(f"drop removes {lost:.0f} s of speech, more than 15 % of the video")
    ch = meta.get("chapters") or []
    ids = [c.get("sentence") for c in ch]
    if len(ch) < 3 or any(type(i) is not int or not 0 <= i < len(S) for i in ids) or ids != sorted(set(ids)):
        err.append("chapters: at least 3, with rising sentence numbers")
    elif any(i in drops for i in ids):
        err.append("a chapter starts on a dropped sentence")
    if any(not 1 <= len(str(c.get("title") or "")) <= 60 for c in ch):
        err.append("every chapter needs a title of at most 60 characters")
    return err


# ------------------------------------------------------------------ cut plan
def plan(tr: dict, drops: set[int], silences: list, yt: dict) -> dict:
    """Source segments on the 30 fps grid + the words on the new clock."""
    W = cut.tighten(tr["words"], silences)
    gone = cut.mark_drops(W)
    for i in drops:
        for k in range(tr["sentences"][i]["w0"], tr["sentences"][i]["w1"] + 1):
            gone[k] = True
    dur, rm = tr["duration"], []
    keep = [k for k in range(len(W)) if not gone[k]]
    if not keep:
        raise UserError("Nothing is left after the cuts.")
    # 1. fillers, repeats and dropped sentences: from the last kept word to the next kept word
    k = 0
    while k < len(W):
        if not gone[k]:
            k += 1
            continue
        j = k
        while j < len(W) and gone[j]:
            j += 1
        a = W[k - 1]["e"] if k else 0.0
        b = W[j]["s"] if j < len(W) else dur
        a, b = min(a + 0.12, W[k]["s"]), max(b - 0.12, W[j - 1]["e"])
        if b - a > 0.08:
            rm.append((a, b))
        k = j
    # 2. long pauses: only where the recording is really silent (so a laugh, a demo or a missed voice stays)
    pad = yt["keep_pause"] / 2
    for a, b in silences:
        heard = any(W[i].get("p", 0) >= 0.5 and a + pad < (W[i]["s"] + W[i]["e"]) / 2 < b - pad for i in keep)
        if b - a > yt["max_pause"] and not heard:
            rm.append((a + pad, b - pad))
    rm.append((0.0, max(0.0, W[keep[0]]["s"] - 0.3)))
    rm.append((min(dur, W[keep[-1]]["e"] + 1.5), dur))
    segs, t = [], 0.0
    for a, b in sorted(rm):
        if a - t >= 0.2:
            segs.append((t, a))
        t = max(t, b)
    if dur - t >= 0.2:
        segs.append((t, dur))
    segs = [(cut.snap(a), cut.snap(b)) for a, b in segs]
    segs = [(a, b) for a, b in segs if b - a >= 4 / FPS]
    words, acc = [], 0.0
    at = iter(keep)
    cur = next(at, None)
    for a, b in segs:
        while cur is not None:
            w = W[cur]
            mid = (w["s"] + w["e"]) / 2
            if mid > b:
                break
            if mid >= a:
                words.append({"w": w["w"], "s": round(max(a, w["s"]) - a + acc, 3), "e": round(min(b, w["e"]) - a + acc, 3),
                              "k": cur})
            cur = next(at, None)
        acc += b - a
    return {"segments": segs, "words": words, "out_duration": round(acc, 3), "removed_s": round(dur - acc, 1)}


def chapters(meta: dict, tr: dict, words: list[dict], offset: float, total: float) -> list[dict]:
    """Chapter times on the finished video: first 00:00, each at least 10 s long (YouTube's rules)."""
    out = []
    for c in meta["chapters"]:
        s = tr["sentences"][c["sentence"]]
        w = next((w for w in words if w["k"] >= s["w0"]), None)
        if w is None:
            continue
        t = 0.0 if not out else max(0.0, w["s"] + offset - 0.2)
        if out and int(t) - int(out[-1]["t"]) < 10:
            continue
        if total - t >= 10:
            out.append({"t": t, "title": c["title"].strip()})
    return out if len(out) >= 3 else []


def srt(words: list[dict], offset: float, prof: dict) -> str:
    """Subtitles: at most 2 lines of 42 characters and 6 s, split at sentence ends and pauses."""
    groups, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        if i + 1 == len(words) or w["w"][-1:] in ".?!" or words[i + 1]["s"] - w["e"] > 0.7:
            groups.append(cur)
            cur = []

    def split(g):
        """Halve a long sentence near its middle, at a comma if there is one, so no word is left alone."""
        text = " ".join(x["w"] for x in g)
        if len(g) < 4 or (len(text) <= 80 and g[-1]["e"] - g[0]["s"] <= 6):
            return [g]
        n, at = 0, []
        for k, x in enumerate(g[:-1]):
            n += len(x["w"]) + 1
            if 1 <= k < len(g) - 2:
                at.append((abs(n - len(text) / 2) - (14 if x["w"][-1:] in ",;:" else 0), k + 1))
        k = min(at)[1]
        return split(g[:k]) + split(g[k:])
    cues = [(c[0]["s"], c[-1]["e"], " ".join(x["w"] for x in c)) for g in groups for c in split(g)]
    out = []
    for n, (a, b, text) in enumerate(cues):
        end = max(b + 0.15, a + 1.0)
        if n + 1 < len(cues):
            end = min(end, cues[n + 1][0] - 0.02)
        text = fix_text(text, prof)
        if len(text) > 42:
            sp = [m.start() for m in re.finditer(" ", text)]
            m = min(sp, key=lambda p: abs(p - len(text) / 2)) if sp else None
            text = text[:m] + "\n" + text[m + 1:] if m else text
        f = lambda t: "{:02d}:{:02d}:{:02d},{:03d}".format(*(lambda ms: (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60,
                                                                        ms % 1000))(int(round(t * 1000))))
        out.append(f"{n + 1}\n{f(a + offset)} --> {f(max(end, a + 0.2) + offset)}\n{text}\n")
    return "\n".join(out)


# ------------------------------------------------------------------ cards and thumbnail
def _grad(w, h, top, bottom):
    from PIL import Image, ImageColor
    a, b = (np.array(ImageColor.getrgb(c), float) for c in (top, bottom))
    t = np.linspace(0, 1, h)[:, None, None]
    return Image.fromarray(np.broadcast_to((a * (1 - t) + b * t), (h, w, 3)).astype(np.uint8))


def _fit(draw, text, font, size, width, lines, height=10 ** 6):
    """Biggest size at which the text fits in the given number of lines."""
    from PIL import ImageFont
    while True:
        f = ImageFont.truetype(str(FONTS_DIR / font), size)
        rows, row = [], ""
        for w in text.split():
            t = f"{row} {w}".strip()
            if row and draw.textlength(t, font=f) > width:
                rows.append(row)
                row = w
            else:
                row = t
        rows.append(row)
        if size <= 20 or (len(rows) <= lines and len(rows) * size * 1.12 <= height
                          and max(draw.textlength(r, font=f) for r in rows) <= width):
            return f, rows
        size -= 4


def _plain(t: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s$%&'’.,!?:+#/()-]", "", t)).strip()   # the fonts have no emoji


def card(path: Path, big: str, small: str, prof: dict):
    from PIL import ImageDraw
    c, f = prof["colors"], prof["fonts"]
    im = _grad(VW, VH, c["bg_top"], c["bg_bottom"])
    d = ImageDraw.Draw(im)
    d.rectangle([48, 48, VW - 49, VH - 49], outline=c["accent"], width=4)
    font, rows = _fit(d, _plain(big), f["title"], 110, 1500, 3)
    lh = font.size * 1.15
    y = VH / 2 - lh * len(rows) / 2 - 30
    for r in rows:
        d.text((VW / 2, y), r, font=font, fill=c["text"], anchor="ma")
        y += lh
    d.rectangle([VW / 2 - 110, y + 22, VW / 2 + 110, y + 28], fill=c["accent"])
    font, rows = _fit(d, _plain(small), f["small"], 46, 1400, 1)
    d.text((VW / 2, y + 60), rows[0], font=font, fill=c["accent"], anchor="ma")
    im.save(path)


def thumbnail(src, info, segs, text: str, prof: dict, out: Path, work: Path, log: Log):
    """1280x720: her frame on the right, up to 5 words on the left."""
    import cv2
    from PIL import Image, ImageDraw
    det, best = None, None
    for i in range(16):
        a, b = segs[int(len(segs) * (i + 0.5) / 16)]
        p = work / "thumb.png"
        ffmpeg(["-ss", f"{(a + b) / 2:.2f}", "-i", src, "-frames:v", "1", "-vf", "scale=1920:-2", p], check=False)
        im = cv2.imread(str(p)) if p.exists() else None
        p.unlink(missing_ok=True)
        if im is None:
            continue
        ih, iw = im.shape[:2]
        sm = cv2.resize(im, (960, int(960 * ih / iw)))
        det = det or cv2.FaceDetectorYN.create(str(ROOT / "assets/models/face_detection_yunet_2023mar.onnx"), "", (320, 320), 0.8)
        det.setInputSize((sm.shape[1], sm.shape[0]))
        _, faces = det.detect(sm)
        score, face = 0.0, None
        if faces is not None:
            f = max(faces, key=lambda f: f[2] * f[3])
            k = iw / 960
            face = [float(v) * k for v in f[:4]]
            x, y, w, h = (max(0, int(v)) for v in face)
            g = cv2.cvtColor(im[y:y + h, x:x + w], cv2.COLOR_BGR2GRAY)
            sharp = float(cv2.Laplacian(cv2.resize(g, (160, 160)), cv2.CV_64F).var())
            front = 1 - min(1, abs((f[8] - f[4]) / max(1, f[6] - f[4]) - 0.5) * 2)     # nose between the eyes
            score = float(f[14]) * (0.4 + front) * np.log1p(sharp)
        if best is None or score > best[0]:
            best = (score, im, face)
    if best is None:
        raise RuntimeError("no frame for the thumbnail")
    _, im, face = best
    if face is None:
        log.note("thumbnail: no face found, a plain frame is used")
    pic = Image.fromarray(im[:, :, ::-1])
    TW, TH, X = 1280, 720, 620
    fw = TW - X
    if face:
        h = min(pic.height, face[3] / 0.42)
        w = h * fw / TH
        if w > pic.width:
            w, h = pic.width, pic.width * TH / fw
        cx, cy = face[0] + face[2] / 2, face[1] + face[3] * 0.62
    else:
        h = pic.height
        w = h * fw / TH
        cx, cy = pic.width / 2, h / 2
    x0 = float(np.clip(cx - w / 2, 0, max(0, pic.width - w)))
    y0 = float(np.clip(cy - h / 2, 0, max(0, pic.height - h)))
    part = pic.crop((int(x0), int(y0), int(x0 + w), int(y0 + h))).resize((fw, TH), Image.LANCZOS)
    c = prof["colors"]
    base = _grad(TW, TH, c["bg_top"], c["bg_bottom"])
    base.paste(part, (X, 0))
    d = ImageDraw.Draw(base)
    d.rectangle([X - 5, 0, X + 4, TH], fill=c["accent"])
    font, rows = _fit(d, _plain(text).upper(), prof["fonts"]["title"], 140, X - 90, 4, 600)
    lh = font.size * 1.1
    y = TH / 2 - lh * len(rows) / 2
    for i, r in enumerate(rows):
        d.text((45, y), r, font=font, fill=c["accent"] if i == len(rows) - 1 and len(rows) > 1 else c["text"])
        y += lh
    base.save(out, quality=92)


# ------------------------------------------------------------------ sound
def read_wav(p) -> np.ndarray:
    with wave.open(str(p), "rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).reshape(-1, w.getnchannels())


def write_wav(p, x: np.ndarray):
    with wave.open(str(p), "wb") as w:
        w.setnchannels(x.shape[1])
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(x.astype(np.int16).tobytes())


def voice_parts(src, info, out: Path, left, log: Log) -> bool:
    """Clean the voice in parts of ~3.5 min (each in its own process, so memory stays small)."""
    vd = out / "voice"
    vd.mkdir(exist_ok=True)
    full = vd / "full.wav"
    if not full.exists():
        tmp = vd / "full_tmp.wav"
        ffmpeg(["-i", src, "-vn", "-ac", "2", "-ar", str(SR), "-af", "aresample=async=1:first_pts=0", "-c:a", "pcm_s16le", tmp])
        tmp.rename(full)
    cuts = vd / "cuts.json"
    if not cuts.exists():
        with wave.open(str(out / "speech16k.wav"), "rb") as w:
            x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        c = [0.0]
        while info["duration"] - c[-1] > VOICE_S * 1.4:
            c.append(round(quiet_point(x, c[-1] + VOICE_S, 20), 2))
        write_json(cuts, c + [None])
    c = json.loads(cuts.read_text())
    slow = 0.0
    for i, (a, b) in enumerate(zip(c, c[1:])):
        done = vd / f"{i:03d}.json"
        if done.exists():
            continue
        if slow * 1.2 > left():
            log(f"voice: {i} of {len(c) - 1} parts done")
            return False
        t, w = time.time(), vd / f"w{i:03d}"
        w.mkdir(exist_ok=True)
        with wave.open(str(full), "rb") as r:
            r.setpos(min(r.getnframes(), int(a * SR)))
            n = r.getnframes() - r.tell() if b is None else int(b * SR) - int(a * SR)
            write_wav(w / "in.wav", np.frombuffer(r.readframes(n), np.int16).reshape(-1, 2))
        code = ("import sys,json;from pathlib import Path;import voice;from common import Log;w=Path(sys.argv[1]);"
                "i=voice.clean(w/'in.wav',w/'out.wav',w,Log());(w/'info.json').write_text(json.dumps(i))")
        subprocess.run([sys.executable, "-c", code, str(w)], cwd=ROOT, check=True, capture_output=True, text=True)
        (w / "out.wav").rename(vd / f"{i:03d}.wav")
        inf = json.loads((w / "info.json").read_text())
        for f in w.iterdir():
            f.unlink()
        w.rmdir()
        write_json(done, {"a": a, "n": n, **inf})
        slow = max(slow, time.time() - t)
    return True


def load_voice(out: Path) -> tuple[np.ndarray, list]:
    vd, parts, sil = out / "voice", [], []
    for i in range(len(json.loads((vd / "cuts.json").read_text())) - 1):
        inf = json.loads((vd / f"{i:03d}.json").read_text())
        x = read_wav(vd / f"{i:03d}.wav")
        if x.shape[1] == 1:
            x = np.repeat(x, 2, 1)
        x = x[:inf["n"]]
        parts.append(np.pad(x, ((0, inf["n"] - len(x)), (0, 0))))
        for a, b in inf.get("silences", []):
            a, b = a + inf["a"], b + inf["a"]
            if sil and a - sil[-1][1] < 0.05:
                sil[-1][1] = b
            else:
                sil.append([a, b])
    return np.concatenate(parts), sil


def cut_audio(x: np.ndarray, segs) -> np.ndarray:
    n = int(0.006 * SR)
    r = np.linspace(0, 1, n)[:, None]
    out = []
    for a, b in segs:
        i, m = round(a * SR), round((b - a) * FPS) * SR // FPS
        y = x[i:i + m].astype(np.float32)
        y = np.pad(y, ((0, m - len(y)), (0, 0)))
        y[:n] *= r
        y[-n:] *= r[::-1]
        out.append(y)
    return np.concatenate(out)


# ------------------------------------------------------------------ picture
def parts_of(segs) -> list[list]:
    """Groups of segments with about PART_S seconds each (long segments are split on the frame grid)."""
    out, cur, acc = [], [], 0.0
    for a, b in segs:
        while b - a > 1e-6:
            take = min(b - a, PART_S - acc)
            if b - a - take < 1.0:
                take = b - a
            cur.append((a, cut.snap(a + take)))
            acc += take
            a = cut.snap(a + take)
            if acc >= PART_S - 1e-3:
                out.append(cur)
                cur, acc = [], 0.0
    return out + ([cur] if cur else [])


def frames(segs) -> int:
    return sum(round((b - a) * FPS) for a, b in segs)


def venc(kbps: int, preset: str) -> list:
    return ["-c:v", "libx264", "-preset", preset, "-crf", "20", "-maxrate", f"{kbps}k", "-bufsize", f"{kbps * 2}k",
            "-profile:v", "high", "-level", "4.1", "-pix_fmt", "yuv420p", "-r", str(FPS), "-g", str(FPS * 2), "-video_track_timescale", "30000"]


FIT = f"scale={VW}:{VH}:force_original_aspect_ratio=decrease:flags=lanczos,pad={VW}:{VH}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p"


def render_part(src, segs, dst: Path, enc: list):
    a0 = max(0.0, segs[0][0] - 0.5)
    e = 0.25 / FPS
    # frames are numbered from the seek point, which is itself on the frame grid
    a0 = cut.snap(a0)
    sel = "+".join(f"between(t,{a - a0 - e:.5f},{b - a0 - e - 1e-4:.5f})" for a, b in segs)
    tmp = dst.with_name("tmp_" + dst.name)
    n = frames(segs)
    ffmpeg(["-ss", f"{a0:.4f}", "-t", f"{segs[-1][1] - a0 + 1:.3f}", "-i", src, "-an", "-vf",
            f"fps={FPS}:start_time=0,select='{sel}',setpts=N/{FPS}/TB,{FIT},tpad=stop_mode=clone:stop_duration=2",
            "-frames:v", str(n), *enc, tmp])
    tmp.rename(dst)


def render(ep: Path, src: str, prof: dict, budget: float, log: Log, preset="veryfast") -> bool:
    if (ep / "youtube.json").exists():
        return True
    t0 = time.time()
    left = lambda: budget - (time.time() - t0)
    tr = json.loads((ep / "transcript.json").read_text(encoding="utf-8"))
    meta = json.loads((ep / "meta.json").read_text(encoding="utf-8"))
    bad = check_meta(meta, tr)
    if bad:
        raise UserError("meta.json: " + "; ".join(bad))
    yt, info = prof["youtube"], probe(src)
    if not voice_parts(src, info, ep, left, log):
        return False
    audio, sil = load_voice(ep)
    pl = plan(tr, drop_set(meta, len(tr["sentences"])), sil, yt)
    vd = ep / "video"
    vd.mkdir(exist_ok=True)
    cards = []
    for kind in ("intro", "outro"):
        f = yt.get(f"{kind}_file")
        cards.append(probe(ROOT / f)["duration"] if f else float(yt[f"{kind}_s"]))
    intro, outro = (round(c * FPS) / FPS for c in cards)
    total = intro + pl["out_duration"] + outro
    kbps = int(min(8000, yt["max_bytes"] * 8 * 0.94 / total / 1000 - 170))
    if kbps < 1500:
        raise UserError("This video is too long for HighLevel's 500 MB limit at good quality. Please split it in two.")
    enc = venc(kbps, preset)
    # a changed plan must never reuse old parts
    key, kf = json.dumps([pl["segments"], enc, meta["title"], yt]), vd / "plan.key"
    if not kf.exists() or kf.read_text() != key:
        for f in vd.iterdir():
            f.unlink()
        kf.write_text(key)
    names = []
    for kind, sec in (("intro", intro), ("outro", outro)):
        dst = vd / f"{kind}.mp4"
        if sec and not dst.exists():
            n = round(sec * FPS)
            if yt.get(f"{kind}_file"):
                ffmpeg(["-i", ROOT / yt[f"{kind}_file"], "-an", "-vf", f"fps={FPS},{FIT},tpad=stop_mode=clone:stop_duration=1",
                        "-frames:v", str(n), *enc, dst])
            else:
                big, small = (meta["title"], yt["intro_line"]) if kind == "intro" else (yt["outro_line"], yt["outro_small"])
                card(vd / f"{kind}.png", big, small, prof)
                ffmpeg(["-loop", "1", "-framerate", str(FPS), "-i", vd / f"{kind}.png", "-vf",
                        f"{FIT},fade=t=in:d=0.4,fade=t=out:st={sec - 0.4:.2f}:d=0.4", "-frames:v", str(n), *enc, dst])
    parts, slow = parts_of(pl["segments"]), 0.0
    for i, p in enumerate(parts):
        dst = vd / f"p{i:03d}.mp4"
        names.append(dst.name)
        if dst.exists():
            continue
        if slow * 1.2 > left():
            log(f"picture: {i} of {len(parts)} parts done")
            return False
        t = time.time()
        render_part(src, p, dst, enc)
        slow = max(slow, time.time() - t)
        log(f"picture part {i + 1}/{len(parts)} ({time.time() - t:.0f}s)")
    if left() < 60 + total / 25 and time.time() - t0 > 30:
        return False
    with log.step("put together"):
        names = (["intro.mp4"] if intro else []) + names + (["outro.mp4"] if outro else [])
        (vd / "list.txt").write_text("".join(f"file '{n}'\n" for n in names))
        y = cut_audio(audio, pl["segments"])
        del audio
        z = lambda s: np.zeros((round(s * FPS) * SR // FPS, 2), np.float32)
        write_wav(vd / "raw_audio.wav", np.concatenate([z(intro), y, z(outro)]))
        import voice
        voice.loudness(vd / "raw_audio.wav", vd / "audio.wav")
        ain, amap = ["-i", "audio.wav"], ["-map", "1:a"]
        files = [(yt.get("intro_file"), 0.0), (yt.get("outro_file"), intro + pl["out_duration"])]
        own = [(f, at) for f, at in files if f and probe(ROOT / f)["has_audio"]]
        if own:
            g = []
            for k, (f, at) in enumerate(own):
                ain += ["-i", str(ROOT / f)]
                g.append(f"[{k + 2}:a]aresample={SR},loudnorm=I=-16:TP=-2,aresample={SR},adelay={int(at * 1000)}:all=1[m{k}]")
            g.append("[1:a]" + "".join(f"[m{k}]" for k in range(len(own))) + f"amix=inputs={len(own) + 1}:normalize=0:duration=first[a]")
            ain, amap = ain + ["-filter_complex", ";".join(g)], ["-map", "[a]"]
        ffmpeg(["-f", "concat", "-safe", "0", "-i", "list.txt", *ain, "-map", "0:v", *amap, "-c:v", "copy", "-c:a", "aac",
                "-b:a", "160k", "-movflags", "+faststart", ep / "youtube_tmp.mp4"], cwd=vd)
    o = probe(ep / "youtube_tmp.mp4")
    if abs(o["duration"] - total) > 0.5:
        raise RuntimeError(f"finished video is {o['duration']:.1f} s, expected {total:.1f} s")
    ch = chapters(meta, tr, pl["words"], intro, total)
    desc = fix_text(meta["description"].strip(), prof)
    if ch:
        desc += "\n\nChapters:\n" + "\n".join(f"{clock(c['t'])} {c['title']}" for c in ch)
    else:
        log.note("chapters: fewer than 3 fit YouTube's 10-second rule, so none were added")
    (ep / "youtube.srt").write_text(srt(pl["words"], intro, prof), encoding="utf-8")
    (ep / "youtube.txt").write_text(f"TITLE\n{meta['title'].strip()}\n\nDESCRIPTION\n{desc}\n\nTAGS\n"
                                    + ", ".join(map(str, meta.get("tags") or [])) + "\n", encoding="utf-8")
    try:
        thumbnail(src, info, pl["segments"], meta["thumbText"], prof, ep / "thumbnail.jpg", vd, log)
        thumb = True
    except Exception as e:  # noqa: BLE001 - optional
        log.note(f"thumbnail failed: {type(e).__name__}: {str(e)[:200]}")
        thumb = False
    (ep / "youtube_tmp.mp4").rename(ep / "youtube.mp4")
    write_json(ep / "youtube.json", {"ok": True, "title": meta["title"].strip(), "description": desc,
               "tags": meta.get("tags") or [], "chapters": ch, "seconds_in": round(info["duration"], 1),
               "seconds_out": round(o["duration"], 1), "removed_s": pl["removed_s"], "cuts": len(pl["segments"]) - 1,
               "bytes": (ep / "youtube.mp4").stat().st_size, "kbps_cap": kbps, "thumbnail": thumb, "notes": log.notes})
    for d in (vd, ep / "voice"):
        for f in d.iterdir():
            f.unlink()
        d.rmdir()
    return True


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["check", "render"])
    ap.add_argument("--ep", required=True)
    ap.add_argument("--in", dest="src")
    ap.add_argument("--profile", default="joi")
    ap.add_argument("--preset", default="veryfast")
    ap.add_argument("--budget", type=float, default=480)
    a = ap.parse_args(argv)
    try:
        prof, ep = load_profile(a.profile), Path(a.ep).resolve()
        if a.cmd == "check":
            bad = check_meta(json.loads((ep / "meta.json").read_text(encoding="utf-8")),
                             json.loads((ep / "transcript.json").read_text(encoding="utf-8")))
            print(json.dumps({"ok": not bad, "errors": bad}, indent=1))
            return 1 if bad else 0
        if not render(ep, str(Path(a.src).resolve()), prof, a.budget, Log(), a.preset):
            return AGAIN
        print((ep / "youtube.json").read_text(encoding="utf-8"))
        return 0
    except Exception as e:  # noqa: BLE001
        print(json.dumps({"ok": False, "error": str(e)[:800], "user_error": isinstance(e, UserError)}))
        return 1


if __name__ == "__main__":
    sys.exit(main())

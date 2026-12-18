#!/usr/bin/env python3
"""Shared tools for long videos (podcasts, webinars, YouTube). Nothing here posts anything.

    python longform.py list --kind podcast                      # files in the GHL Media folder (JSON)
    python longform.py pull --url URL --bytes N --out ep/raw.mp4   # resumable download
    python longform.py pull --drive ID --bytes N --out ep/raw.mp4  # same, file in the link-shared Google Drive folder
    python longform.py transcribe --in ep/raw.mp4 --out ep      # resumable: exit 3 = run the same command again
    python longform.py deliver --files a.mp4 b.jpg --name ID    # upload finished files to GHL Media (no post)

Commands stop themselves after --budget seconds and continue where they stopped, so a 60-90 min recording fits
the cloud's 10-minute limit per command. Exit codes: 0 done, 3 not finished yet (run again), 1 failed.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np

from common import ROOT, Log, ffmpeg, probe, write_json

SR = 16000
CHUNK = 240.0            # seconds of audio per transcript chunk
AGAIN = 3
DRIVE_HOST = "drive.usercontent.google.com"
DOWNLOAD_HOSTS = {"files.leadconnectorhq.com", DRIVE_HOST}
VIDEO_EXT = (".mp4", ".mov", ".m4v", ".webm", ".mkv")
MAX_IN_BYTES, MAX_IN_S = 4_500_000_000, 3 * 3600


class UserError(RuntimeError):
    """A problem to show on the card in plain words."""


def load_profile(name: str) -> dict:
    if not re.fullmatch(r"[a-z0-9_-]+", name):
        raise UserError("bad profile name")
    return json.loads((ROOT / "profiles" / f"{name}.json").read_text(encoding="utf-8"))


# ------------------------------------------------------------------ HighLevel Media
def _ghl(path: str, params: dict) -> dict:
    import requests

    from ghl_upload import BASE, headers
    r = requests.get(BASE + path, params=params, headers=headers(), timeout=60)
    if r.status_code >= 300:
        raise RuntimeError(f"GHL {path}: HTTP {r.status_code}")
    return r.json()


def find_files(profile: dict, kind: str, get=_ghl) -> list[dict]:
    """Videos inside the profile's folder for this kind (podcast | youtube), oldest first."""
    base = {"altId": profile["location"], "altType": "location", "sortBy": "createdAt", "sortOrder": "asc"}

    def pages(extra):
        out, off = [], 0
        while True:
            got = get("/medias/files", {**base, **extra, "limit": "100", "offset": str(off)}).get("files") or []
            out += got
            off += len(got)
            if len(got) < 100 or off >= 2000:
                return out

    parent = ""
    for name in profile["folders"][kind]:
        q = {"type": "folder", **({"parentId": parent} if parent else {})}
        hit = next((f for f in pages(q) if str(f.get("name", "")).strip().lower() == name.lower()
                    and not f.get("deleted") and (f.get("parentId") or "") == parent), None)
        if not hit:
            raise UserError(f'The folder "{" / ".join(profile["folders"][kind])}" does not exist in Media Storage.')
        parent = str(hit.get("_id") or hit.get("id"))
    out = []
    for f in pages({"type": "file", "parentId": parent}):
        is_video = str(f.get("contentType", "")).startswith("video/") or str(f.get("name", "")).lower().endswith(VIDEO_EXT)
        if f.get("deleted") or f.get("pendingUpload") or not is_video or (f.get("parentId") or "") != parent:
            continue
        out.append({"id": str(f.get("_id") or f.get("id")), "name": f.get("name"), "bytes": f.get("size"),
                    "url": f.get("url"), "createdAt": f.get("createdAt"), "kind": kind})
    return out


def drive_url(file_id: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{10,100}", file_id or ""):
        raise UserError("This is not a Google Drive file.")
    return f"https://{DRIVE_HOST}/download?id={file_id}&export=download&confirm=t"


def pull(url: str, dst: Path, size: int | None, budget: float, log: Log) -> bool:
    """Resumable download. True = complete."""
    import requests
    u = urlsplit(url)
    if u.scheme != "https" or u.hostname not in DOWNLOAD_HOSTS:
        raise UserError("This file link is not from Google Drive or HighLevel Media, so it was not opened.")
    if size and size > MAX_IN_BYTES:
        raise UserError("The file is bigger than 4.5 GB. Export a 1080p version and upload that.")
    dst.parent.mkdir(parents=True, exist_ok=True)
    part, t0 = dst.with_suffix(dst.suffix + ".part"), time.time()
    if dst.exists() and (not size or dst.stat().st_size == size):
        return True
    have = part.stat().st_size if part.exists() else 0
    if size and have > size:
        part.unlink()
        have = 0
    if not (size and have == size):
        with requests.get(url, headers={"Range": f"bytes={have}-"} if have else {}, stream=True, timeout=60,
                          allow_redirects=False) as r:
            if u.hostname == DRIVE_HOST and (r.status_code in (302, 303, 401, 403, 404)
                                             or "text/html" in r.headers.get("Content-Type", "")):
                raise UserError("Google Drive did not give the video. Check that it is in the folder "
                                "Joi Podcast Uploads and that the folder is shared as Anyone with the link.")
            if r.status_code not in (200, 206):
                raise RuntimeError(f"download: HTTP {r.status_code}")
            if r.status_code == 200:
                have = 0
            with part.open("ab" if have else "wb") as fh:
                for block in r.iter_content(1 << 20):
                    fh.write(block)
                    have += len(block)
                    if have > MAX_IN_BYTES:
                        raise UserError("The file is bigger than 4.5 GB. Export a 1080p version and upload that.")
                    if time.time() - t0 > budget:
                        log(f"downloaded {have / 1e6:.0f} MB so far")
                        return False
    if size and part.stat().st_size != size:
        raise RuntimeError(f"download incomplete: {part.stat().st_size} of {size} bytes")
    part.rename(dst)
    return True


# ------------------------------------------------------------------ transcript
def quiet_point(audio: np.ndarray, t: float, reach: float = 12.0) -> float:
    """Quietest 0.4 s near t (seconds), so a chunk border never lands inside a word."""
    a, b = max(0, int((t - reach) * SR)), min(len(audio), int((t + reach) * SR))
    f = int(0.1 * SR)
    x = audio[a:a + (b - a) // f * f].reshape(-1, f)
    if len(x) < 4:
        return t
    e = np.convolve((x ** 2).mean(1), np.ones(4) / 4, "valid")
    return (a + (int(e.argmin()) + 2) * f) / SR


def chunk_borders(audio: np.ndarray, chunk: float = CHUNK) -> list[tuple[float, float]]:
    dur, cuts = len(audio) / SR, [0.0]
    while dur - cuts[-1] > chunk * 1.4:
        cuts.append(round(quiet_point(audio, cuts[-1] + chunk), 2))
    cuts.append(round(dur, 3))
    return list(zip(cuts, cuts[1:]))


def decode16k(src, wav: Path) -> np.ndarray:
    import wave
    if not wav.exists():
        tmp = wav.with_name("tmp_" + wav.name)
        # aresample async keeps audio time = video time when a recording has gaps
        ffmpeg(["-i", src, "-vn", "-ac", "1", "-ar", str(SR), "-af", "aresample=async=1:first_pts=0",
                "-c:a", "pcm_s16le", tmp])
        tmp.rename(wav)
    with wave.open(str(wav), "rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0


def join_words(segs, offset: float) -> list[dict]:
    words: list[dict] = []
    for seg in segs:
        for w in seg.words or []:
            t = w.word.strip()
            if not t:
                continue
            if words and t[0] in "'’" and w.start + offset - words[-1]["e"] < 0.3:
                words[-1]["w"] += t
                words[-1]["e"] = round(max(w.end + offset, words[-1]["e"]), 3)
                continue
            words.append({"w": t, "s": round(w.start + offset, 3),
                          "e": round(max(w.end, w.start + 0.05) + offset, 3), "p": round(w.probability, 3)})
    return words


def transcribe(src, out: Path, profile: dict, budget: float, log: Log, chunk: float = CHUNK) -> bool:
    """Writes transcript.json when complete. Finished chunks are kept, so it can be stopped and run again."""
    if (out / "transcript.json").exists():
        return True
    t0 = time.time()
    try:
        info = probe(src)
    except RuntimeError:
        raise UserError("This file could not be opened as a video. Please export it again as MP4 and upload it.") from None
    if not info["has_audio"]:
        raise UserError("The video has no sound, so there is nothing to clip or caption.")
    if info["duration"] > MAX_IN_S:
        raise UserError("The video is longer than 3 hours. Please split it and upload the parts.")
    cdir = out / "chunks"
    cdir.mkdir(parents=True, exist_ok=True)
    audio = decode16k(src, out / "speech16k.wav")
    bf = cdir / "borders.json"           # kept, so a second run always continues with the same parts
    if not bf.exists():
        write_json(bf, chunk_borders(audio, chunk))
    borders = [tuple(b) for b in json.loads(bf.read_text(encoding="utf-8"))]
    model = name = None
    slowest = 0.0
    for i, (a, b) in enumerate(borders):
        f = cdir / f"{i:03d}.json"
        if f.exists():
            continue
        if slowest and time.time() - t0 + slowest * 1.2 > budget:
            log(f"transcript: {i} of {len(borders)} parts done")
            return False
        if model is None:
            from transcribe import load_model
            model, name = load_model(log)
            if model is None:
                raise RuntimeError(f"speech model: {name}")
        t = time.time()
        segs, _ = model.transcribe(audio[int(a * SR):int(b * SR)], language=profile.get("language") or None,
                                   word_timestamps=True, vad_filter=True, beam_size=2,
                                   vad_parameters={"min_silence_duration_ms": 300},
                                   initial_prompt=profile.get("vocab"), condition_on_previous_text=False,
                                   temperature=[0.0, 0.4])   # one retry at most, so the time stays predictable
        tmp = f.with_suffix(".tmp")
        write_json(tmp, {"model": name, "a": a, "b": b, "words": join_words(segs, a)})
        tmp.rename(f)
        slowest = max(slowest, time.time() - t)
        log(f"transcript part {i + 1}/{len(borders)} ({time.time() - t:.0f}s)")
    parts = [json.loads((cdir / f"{i:03d}.json").read_text(encoding="utf-8")) for i in range(len(borders))]
    words = [w for p in parts for w in p["words"]]
    if len(words) < 20:
        raise UserError("Almost no speech was found in this video.")
    write_json(out / "transcript.json", {"mode": "whisper", "model": parts[0]["model"], "duration": info["duration"],
                                         "words": words, "sentences": sentences(words)})
    return True


ABBR = {"mr.", "mrs.", "ms.", "dr.", "esq.", "inc.", "vs.", "st.", "jr.", "sr.", "e.g.", "i.e.", "u.s.", "a.m.", "p.m."}


def sentences(words: list[dict], max_words: int = 45) -> list[dict]:
    """Sentences with word index ranges: {i, s, e, w0, w1, text, end} (end = it really ends with . ? or !)."""
    out, a = [], 0
    for k, w in enumerate(words):
        stop = w["w"][-1:] in ".?!…" and w["w"].lower() not in ABBR
        last = k == len(words) - 1
        gap = 0 if last else words[k + 1]["s"] - w["e"]
        if stop or last or gap > 1.5 or k - a + 1 >= max_words:
            out.append({"i": len(out), "s": words[a]["s"], "e": w["e"], "w0": a, "w1": k, "end": bool(stop),
                        "text": " ".join(x["w"] for x in words[a:k + 1])})
            a = k + 1
    return out


def clock(t: float) -> str:
    t = int(t)
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60:02d}:{t % 60:02d}"


def outline(tr: dict) -> str:
    return "\n".join(f"[{s['i']}] {clock(s['s'])} ({s['e'] - s['s']:.0f}s) {s['text']}" for s in tr["sentences"])


def fix_text(text: str, profile: dict) -> str:
    for pat, good in profile.get("fix_words", {}).items():
        text = re.sub(pat, lambda m: good + ("s" if re.search(r"'?s$", m[0], re.I) and good == "LLC" else ""), text, flags=re.I)
    return text


# ------------------------------------------------------------------ finished files -> GHL Media
def deliver(files: list[Path], name: str) -> dict:
    import mimetypes

    import requests

    from ghl_upload import BASE, headers
    out = {}
    for p in files:
        limit = 500_000_000 if p.suffix == ".mp4" else 25_000_000
        if p.stat().st_size > limit:
            raise RuntimeError(f"{p.name} is over HighLevel's limit of {limit // 1_000_000} MB")
        # streamed multipart body: requests would load a 470 MB file into memory twice
        from urllib3.filepost import choose_boundary
        bd = choose_boundary()
        mt = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        head = (f'--{bd}\r\nContent-Disposition: form-data; name="name"\r\n\r\n{name}-{p.name}\r\n'
                f'--{bd}\r\nContent-Disposition: form-data; name="file"; filename="{name}-{p.name}"\r\n'
                f"Content-Type: {mt}\r\n\r\n").encode()
        tail = f"\r\n--{bd}--\r\n".encode()

        class Body:
            def __len__(self):
                return len(head) + p.stat().st_size + len(tail)

            def __iter__(self):
                yield head
                with p.open("rb") as fh:
                    while block := fh.read(1 << 20):
                        yield block
                yield tail

        h = {**headers(), "Content-Type": f"multipart/form-data; boundary={bd}", "Content-Length": str(len(Body()))}
        r = requests.post(f"{BASE}/medias/upload-file", headers=h, data=Body(), timeout=540)
        if r.status_code >= 300 or not r.json().get("url"):
            raise RuntimeError(f"upload {p.name}: HTTP {r.status_code}")
        out[p.name] = {"url": r.json()["url"], "fileId": r.json().get("fileId")}
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["list", "pull", "transcribe", "deliver"])
    ap.add_argument("--profile", default="joi")
    ap.add_argument("--kind", choices=["podcast", "youtube"])
    ap.add_argument("--url")
    ap.add_argument("--drive", help="Google Drive file id")
    ap.add_argument("--bytes", type=int)
    ap.add_argument("--in", dest="src")
    ap.add_argument("--out")
    ap.add_argument("--files", nargs="+")
    ap.add_argument("--name", default="long")
    ap.add_argument("--budget", type=float, default=480)
    ap.add_argument("--chunk", type=float, default=CHUNK, help="seconds of audio per part (smaller on a slow computer)")
    a = ap.parse_args(argv)
    log = Log()
    try:
        prof = load_profile(a.profile)
        if a.cmd == "list":
            print(json.dumps([f for k in ([a.kind] if a.kind else prof["folders"]) for f in find_files(prof, k)], indent=1))
            return 0
        if a.cmd == "pull":
            return 0 if pull(drive_url(a.drive) if a.drive else a.url, Path(a.out), a.bytes, a.budget, log) else AGAIN
        if a.cmd == "deliver":
            print(json.dumps(deliver([Path(f) for f in a.files], a.name), indent=1))
            return 0
        out = Path(a.out).resolve()
        out.mkdir(parents=True, exist_ok=True)
        if not transcribe(str(Path(a.src).resolve()), out, prof, a.budget, log, a.chunk):
            return AGAIN
        tr = json.loads((out / "transcript.json").read_text(encoding="utf-8"))
        (out / "outline.txt").write_text(outline(tr), encoding="utf-8")
        log(f"transcript ready: {len(tr['words'])} words, {len(tr['sentences'])} sentences -> outline.txt")
        return 0
    except Exception as e:  # noqa: BLE001
        print(json.dumps({"ok": False, "error": str(e)[:500], "user_error": isinstance(e, UserError)}))
        return 1


if __name__ == "__main__":
    sys.exit(main())

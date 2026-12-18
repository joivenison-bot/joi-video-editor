"""Follow the person who is talking: turns a landscape clip into 1080x1920, cropped on the speaker.

Faces: YuNet (assets/models) at 10 pictures per second. Within one camera shot, faces are grouped by position. With
two or more people on screen, the one whose mouth moves most (compared with the rest of the face) is the speaker.
The crop only jumps when another person clearly takes over, and stays at least 1.5 s. No identity is worked out.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np

from common import FPS, H, ROOT, W, Log, ffmpeg, ffmpeg_exe

MODEL = ROOT / "assets" / "models" / "face_detection_yunet_2023mar.onnx"
RATE, SW = 10, 960
DW, EVERY = 640, 2     # faces are searched on a smaller picture, on every 2nd sample (same result, ~5x faster)
HOLD = 1.5           # seconds a speaker keeps the picture at least
CLEAR = 1.35         # another mouth must move this much more to take over
MAX_ZOOM = 1.7


def _frames(src, info, rate=RATE, width=SW):
    h = int(round(width * info["height"] / info["width"] / 2) * 2)
    p = subprocess.Popen([ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(src), "-an", "-vf",
                          f"fps={rate},scale={width}:{h}", "-pix_fmt", "bgr24", "-f", "rawvideo", "-"],
                         stdout=subprocess.PIPE)
    try:
        while True:
            b = p.stdout.read(width * h * 3)
            if len(b) < width * h * 3:
                break
            yield np.frombuffer(b, np.uint8).reshape(h, width, 3)
    finally:
        p.stdout.close()
        p.kill()
        p.wait()


def cut_frames(diffs: list[float]) -> list[int]:
    """Frames (30 fps) where a new camera shot starts: a jump far above the movement around it."""
    d, out = np.asarray(diffs, float), []
    for i in np.flatnonzero(d > 5):
        near = np.concatenate([d[max(0, i - 12):i], d[i + 1:i + 13]])
        if d[i] > 6 * (float(np.percentile(near, 75)) if len(near) else 0) + 2 and (not out or i - out[-1] >= 6):
            out.append(int(i))
    return out


def camera_cuts(src, info) -> list[int]:
    prev, diffs = None, []
    for im in _frames(src, info, FPS, 96):
        im = im.astype(np.float32)
        diffs.append(0.0 if prev is None else float(np.abs(im - prev).mean()))
        prev = im
    return cut_frames(diffs)


def detect(src, info, cuts=()) -> list[dict]:
    """Per sampled frame: {cut: new camera shot, faces: [{cx, cy, h, mouth, eyes}]} (positions 0..1)."""
    import cv2
    det, out, found, k = None, [], None, DW / SW
    new = {-(-c * RATE // FPS) for c in cuts}        # first sample that shows the new shot
    for n, im in enumerate(_frames(src, info)):
        ih, iw = im.shape[:2]
        if det is None:
            dh = int(round(ih * k))
            det = cv2.FaceDetectorYN.create(str(MODEL), "", (DW, dh), 0.7, 0.3, 50)
        cut = n in new
        faces = []
        if cut or n % EVERY == 0:
            _, found = det.detect(cv2.resize(im, (DW, dh), interpolation=cv2.INTER_AREA))
            found = None if found is None else found[:, :14] / k
        g = None if found is None else cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
        for f in (found if found is not None else []):
            x, y, w, h = f[:4]
            if h < 0.05 * ih:
                continue
            mx, my = (f[10] + f[12]) / 2, (f[11] + f[13]) / 2

            def patch(cx, cy, pw, ph):
                return cv2.getRectSubPix(g, (max(4, int(pw)), max(4, int(ph))), (float(cx), float(cy)))
            faces.append({"cx": float((x + w / 2) / iw), "cy": float((y + h / 2) / ih), "h": float(h / ih),
                          "mouth": cv2.resize(patch(mx, my + h * 0.04, w * 0.6, h * 0.34), (24, 16)).astype(np.float32),
                          "eyes": cv2.resize(patch(x + w / 2, y + h * 0.3, w * 0.8, h * 0.3), (24, 16)).astype(np.float32)})
        out.append({"cut": cut, "faces": faces})
    return out


def _motion(a: np.ndarray, b: np.ndarray) -> float:
    n = lambda p: (p - p.mean()) / (p.std() + 8)
    return float(np.abs(n(a) - n(b)).mean())


def tracks_of(shot: list[dict]) -> list[dict]:
    """Group the faces of one camera shot by position; per track a talking score for every frame."""
    tr: list[dict] = []
    for k, fr in enumerate(shot):
        used = set()
        for f in sorted(fr["faces"], key=lambda f: -f["h"]):
            best = min((t for i, t in enumerate(tr) if i not in used),
                       key=lambda t: abs(t["cx"] - f["cx"]) + abs(t["cy"] - f["cy"]), default=None)
            if best is None or abs(best["cx"] - f["cx"]) > max(0.07, f["h"] * 0.6):
                best = {"seen": {}, "score": np.zeros(len(shot))}
                tr.append(best)
            used.add(next(i for i, t in enumerate(tr) if t is best))
            last = best["seen"].get(k - 1)
            if last:
                best["score"][k] = max(0.0, _motion(f["mouth"], last["mouth"]) - 0.7 * _motion(f["eyes"], last["eyes"]))
            best["seen"][k] = f
            best["cx"], best["cy"] = f["cx"], f["cy"]
    tr = [t for t in tr if len(t["seen"]) >= max(2, 0.15 * len(shot))]
    k = np.ones(RATE) / RATE            # one-second average
    for t in tr:
        t["talk"] = np.convolve(np.pad(t["score"], RATE // 2, mode="edge"), k, "same")[RATE // 2:][:len(shot)]
    return tr


def choose(tr: list[dict], n: int) -> list[int]:
    """Track index per frame, with a minimum hold so the picture never flickers."""
    if len(tr) <= 1:
        return [0] * n
    S = np.stack([t["talk"] for t in tr])
    first = S[:, :min(n, 2 * RATE)].mean(1)
    cur, since, out, want = int(first.argmax()), 0, [], 0
    for k in range(n):
        b = int(S[:, k].argmax())
        want = want + 1 if b != cur and S[b, k] > CLEAR * S[cur, k] + 0.02 else 0
        if want >= int(0.6 * RATE) and k - since >= HOLD * RATE:
            # the change was heard 'want' frames ago: move the picture back to there
            back = max(since + int(HOLD * RATE), k - want + 1)
            out[back:] = [b] * (k - back)
            cur, since, want = b, back, 0
        out.append(cur)
    return out


def plan(src, info, log: Log) -> dict:
    cuts = camera_cuts(src, info)
    fr = detect(src, info, cuts)
    exact = {-(-c * RATE // FPS): c / FPS for c in cuts}       # the crop changes on the same frame as the camera
    if not fr:
        return {"mode": "keep", "segments": [], "people": 0}
    starts = [0] + [i for i, f in enumerate(fr) if f["cut"]] + [len(fr)]
    segs, people, hs = [], 0, []
    for a, b in zip(starts, starts[1:]):
        if b <= a:
            continue
        shot = fr[a:b]
        tr = tracks_of(shot)
        people = max(people, len(tr))
        if not tr:
            segs.append([a, b, None])
            continue
        pick, i = choose(tr, len(shot)), 0
        while i < len(pick):
            j = i
            while j < len(pick) and pick[j] == pick[i]:
                j += 1
            t = tr[pick[i]]
            pts = [f for k, f in t["seen"].items() if i <= k < j] or list(t["seen"].values())
            pos = (float(np.median([f["cx"] for f in pts])), float(np.median([f["cy"] for f in pts])))
            hs += [f["h"] for f in pts]
            segs.append([a + i, a + j, pos])
            i = j
    seen = sum(b - a for a, b, p in segs if p)
    if seen < 0.35 * len(fr):
        log.note("speaker: no face for most of this clip, the whole picture is kept")
        return {"mode": "keep", "segments": [], "people": people}
    last = next(p for _, _, p in segs if p)
    for s in segs:                       # a moment without a face keeps the previous framing
        s[2] = last = s[2] or last
    segs = [{"start": exact.get(a, a / RATE), "end": exact.get(b, b / RATE), "cx": round(p[0], 4), "cy": round(p[1], 4)} for a, b, p in segs]
    return {"mode": "follow", "segments": segs, "people": people, "face_h": round(float(np.median(hs)), 3)}


def render(src, info, pl: dict, out: Path, start: float = 0.0, dur: float | None = None, preset="veryfast"):
    """1080x1920 clip following the plan (same length, sound copied through)."""
    w, h = info["width"], info["height"]
    zoom = float(np.clip(0.19 / max(pl["face_h"], 0.01), 1.0, MAX_ZOOM))
    ch = int(h / zoom / 2) * 2
    cw = int(min(w, ch * W / H) / 2) * 2
    pos = [(s["start"], int(np.clip(s["cx"] * w - cw / 2, 0, w - cw)), int(np.clip(s["cy"] * h - ch * 0.36, 0, h - ch)))
           for s in pl["segments"]]

    def steps(k):
        e = str(pos[-1][k])
        for i in range(len(pos) - 2, -1, -1):
            e = f"if(lt(t,{pos[i + 1][0] - 0.25 / FPS:.4f}),{pos[i][k]},{e})"
        return e
    ffmpeg(["-i", src, "-vf", f"fps={FPS},crop={cw}:{ch}:x='{steps(1)}':y='{steps(2)}',scale={W}:{H}:flags=lanczos,setsar=1",
            "-c:v", "libx264", "-preset", preset, "-crf", "16", "-pix_fmt", "yuv420p", "-c:a", "copy", out])

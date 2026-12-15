"""Rendering with ffmpeg: framing (9:16 crop on the face, or fit + blurred background for screen shares),
jump cuts (frame-accurate select for video, sample-accurate atrim for audio), T1 zoom punches, ASS graphics,
emoji overlays, -14 LUFS loudness (voice.py), H.264 High + AAC 48 kHz. Then edited_24mb.mp4 (2-pass
to fit the HighLevel 25 MB file limit) and cover.jpg.
"""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

from common import FONTS_DIR, FPS, H, W, Log, ffmpeg



def analyse_look(workdir: Path, info: dict, log: Log) -> dict:
    """Gentle automatic picture correction from the sampled frames: lifts a dark ROOM, removes a colour cast,
    sharpens / de-noises small sources. Small limits on purpose: skin tones must stay true."""
    look = {"gamma": 1.0, "r": 1.0, "b": 1.0, "filter": ""}
    try:
        import cv2  # type: ignore
        import numpy as np
        ims = [cv2.imread(str(p)) for p in sorted((workdir / "faces").glob("f*.jpg"))]
        ims = [cv2.resize(i, (90, 160)).astype(np.float32) for i in ims if i is not None]
        if not ims:
            return look
        px = np.concatenate([i.reshape(-1, 3) for i in ims])
        y = px @ np.array([0.0722, 0.7152, 0.2126], np.float32)
        med, p90 = float(np.median(y)) / 255, float(np.percentile(y, 90)) / 255
        dark = min(0.34 - med, 0.80 - p90)
        look["gamma"] = round(1 + float(np.clip(dark * 1.0, 0, 0.22)), 3)
        # colour cast from near-grey, mid-bright pixels only (walls, papers), never from skin or clothes
        sat = px.max(1) - px.min(1)
        grey = px[(sat < 0.16 * px.max(1) + 4) & (y > 60) & (y < 235)]
        if len(grey) > 0.04 * len(px):
            b, g, r = grey.mean(0)
            look["r"] = round(float(np.clip(1 + (g / r - 1) * 0.3, 0.98, 1.03)), 3)
            look["b"] = round(float(np.clip(1 + (g / b - 1) * 0.3, 0.98, 1.03)), 3)
        f = []
        if med < 0.22 or info["width"] < 700:
            f.append("hqdn3d=1.2:1.0:3:3")
        if look["gamma"] > 1.02 or look["r"] != 1 or look["b"] != 1:
            f.append(f"eq=gamma={look['gamma']}:gamma_r={look['r']}:gamma_b={look['b']}:contrast=1.03:saturation=1.05")
        look["filter"] = ",".join(f)
        look["sharpen"] = "unsharp=5:5:0.5:5:5:0" if info["width"] < 1000 else "unsharp=3:3:0.25:3:3:0"
    except Exception as e:  # noqa: BLE001 - cosmetic only
        log.note(f"picture correction skipped ({type(e).__name__}: {e})")
    return look


def face_box_out(info: dict, fr: dict) -> dict | None:
    """Chin and head-top height (output px) over the whole clip, so text stays off the face."""
    if not fr.get("face"):
        return None
    _, (fx, fy) = base_chain(info, fr)
    if fr["mode"] == "fit":
        return None
    s = max(W / info["width"], H / info["height"])
    fh = fr["face"]["h"] * info["height"] * s
    drop = (fr["face"].get("cy_low", fr["face"]["cy"]) - fr["face"]["cy"]) * info["height"] * s
    return {"chin": fy + drop + fh * 0.56, "top": fy - fh * 0.75, "h": fh}


# ------------------------------------------------------------------ framing
def analyse_framing(src, info: dict, workdir: Path, log: Log) -> dict:
    """Find the face (OpenCV Haar, optional). Returns mode + face centre (normalised source coords)."""
    w, h, dur = info["width"], info["height"], info["duration"]
    face = None
    try:
        import cv2  # type: ignore
        import numpy as np  # noqa: F401
        casc = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        fdir = workdir / "faces"
        fdir.mkdir(exist_ok=True)
        n = 10
        found = []
        for k in range(n):
            t = dur * (k + 0.5) / n
            out = fdir / f"f{k}.jpg"
            ffmpeg(["-ss", f"{t:.2f}", "-i", src, "-frames:v", "1", "-vf", "scale=640:-2", "-q:v", "4", out],
                   check=False)
            img = cv2.imread(str(out)) if out.exists() else None
            if img is None:
                continue
            g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            ih, iw = g.shape
            faces = casc.detectMultiScale(g, scaleFactor=1.1, minNeighbors=6, minSize=(int(iw * 0.04),) * 2)
            if len(faces):
                x, y, fw, fh = max(faces, key=lambda f: f[2] * f[3])
                found.append((float((x + fw / 2) / iw), float((y + fh / 2) / ih), float(fh / ih)))
        if found:
            found.sort(key=lambda f: f[2])
            med = found[len(found) // 2]
            xs = sorted(f[0] for f in found)
            ys = sorted(f[1] for f in found)
            face = {"cx": xs[len(xs) // 2], "cy": ys[len(ys) // 2], "cy_low": ys[int(len(ys) * 0.8)], "h": med[2], "hits": len(found)}
    except ImportError:
        log.note("OpenCV not installed: no face detection, using centre framing")
    except Exception as e:
        log.note(f"face detection failed ({type(e).__name__}: {e}); using centre framing")

    portrait = h >= w * 1.2
    if portrait:
        mode = "cover"
    elif face and face["h"] >= 0.16:
        mode = "face-crop"
    else:
        mode = "fit"  # screen share / wide shot: keep the whole frame, blurred background
    return {"mode": mode, "face": face, "portrait": portrait}


def base_chain(info: dict, fr: dict) -> tuple[str, tuple[float, float]]:
    """Filter chain [vsel] -> [base] (1080x1920). Returns (chain, face position in output px)."""
    w, h = info["width"], info["height"]
    face = fr["face"] or {"cx": 0.5, "cy": 0.38, "h": 0.2}
    if fr["mode"] in ("cover", "face-crop"):
        s = max(W / w, H / h)
        sw, sh = int(round(w * s / 2) * 2), int(round(h * s / 2) * 2)
        x = min(max(face["cx"] * sw - W / 2, 0), sw - W)
        y = min(max(face["cy"] * sh - H * 0.36, 0), sh - H)  # eyes ~30-36 % height
        chain = f"[vsel]scale={sw}:{sh}:flags=lanczos,crop={W}:{H}:{int(x)}:{int(y)},setsar=1[base]"
        fpos = (face["cx"] * sw - int(x), face["cy"] * sh - int(y))
    else:
        fh = int(round(W * h / w / 2) * 2)
        top = 470 if fh <= 700 else max(0, int((H - fh) / 2 - 150))
        chain = (f"[vsel]split=2[bgsrc][fgsrc];"
                 f"[bgsrc]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                 f"boxblur=luma_radius=40:luma_power=2,eq=brightness=-0.10:saturation=1.1[bg];"
                 f"[fgsrc]scale={W}:{fh}:flags=lanczos[fg];"
                 f"[bg][fg]overlay=0:{top},setsar=1[base]")
        fpos = (face["cx"] * W, top + face["cy"] * fh)
    return chain, fpos


def _between_sum(intervals, var="t") -> str:
    # [a-8ms, b-8ms): takes exactly (b-a)*30 frames even when a/b carry rounding error or the source starts at
    # a small offset (frames at k/30 + offset); a plain between(t,a,b) dropped boundary frames -> A/V drift.
    e = 0.25 / FPS
    return "+".join(f"between({var},{a - e:.5f},{b - e - 0.0001:.5f})" for a, b in intervals) or "0"


# ------------------------------------------------------------------ audio
def render_audio(src, info, segments, out_duration, workdir: Path, log: Log) -> Path:
    wav = workdir / "cut_audio.wav"
    if not info["has_audio"]:
        ffmpeg(["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", f"{out_duration:.3f}", wav])
        return wav
    n = len(segments)
    parts = [f"[0:a]aresample=48000,asplit={n}" + "".join(f"[as{i}]" for i in range(n)) + ";"] if n > 1 else \
        ["[0:a]aresample=48000[as0];"]
    for i, (a, b) in enumerate(segments):
        parts.append(f"[as{i}]atrim=start={a:.4f}:end={b:.4f},asetpts=PTS-STARTPTS,"
                     f"afade=t=in:d=0.006,afade=t=out:st={max(0, b - a - 0.008):.4f}:d=0.008[ac{i}];")
    parts.append("".join(f"[ac{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1[acat]")
    raw = workdir / "cut_raw.wav"
    ffmpeg(["-i", src, "-filter_complex", "".join(parts), "-map", "[acat]", "-ac", "2", "-c:a", "pcm_s16le", raw])
    import voice
    voice.loudness(raw, wav)  # the clean-up already ran on the whole recording; only re-level after the cuts
    return wav


def measure_lufs(path) -> float | None:
    p = ffmpeg(["-i", path, "-af", "loudnorm=I=-14:TP=-1:print_format=json", "-f", "null", "-"], check=False)
    m = re.search(r"\"input_i\"\s*:\s*\"(-?[\d.]+)\"", p.stderr)
    return float(m.group(1)) if m else None


# ------------------------------------------------------------------ video
def picture_graph(info, plan, framing, window=None) -> tuple[list[str], str]:
    """Filter graph [0:v] -> cut, colour-corrected, framed, zoomed 1080x1920 picture. window = (start, end) keeps
    only that part of the output timeline (timestamps unchanged)."""
    chain, (fx, fy) = base_chain(info, framing)
    look = framing.get("look") or {}
    pre = f",trim=start={window[0] - 0.25 / FPS:.5f}:end={window[1] - 0.25 / FPS:.5f}" if window else ""
    g = [f"[0:v]fps={FPS},select='{_between_sum(plan['segments'])}',setpts=N/{FPS}/TB{pre}"
         + (f",{look['filter']}" if look.get("filter") else "") + "[vsel]", chain]
    last = "base"
    if look.get("sharpen"):
        g.append(f"[base]{look['sharpen']}[shp]")
        last = "shp"
    for z in sorted({s["zoom"] for s in plan["shots"] if s["zoom"] > 1.0}):
        iv = [(s["start"], s["end"]) for s in plan["shots"] if s["zoom"] == z]
        n = int(round(z * 100))
        zw, zh = int(round(W * z / 2) * 2), int(round(H * z / 2) * 2)
        zx = int(min(max(fx * (z - 1), 0), zw - W))
        zy = int(min(max(fy * (z - 1), 0), zh - H))
        g.append(f"[{last}]split=2[p{n}][q{n}];[q{n}]scale={zw}:{zh}:flags=bicubic,crop={W}:{H}:{zx}:{zy}[r{n}];"
                 f"[p{n}][r{n}]overlay=0:0:enable='{_between_sum(iv)}'[z{n}]")
        last = f"z{n}"
    return g, last


def render_video(src, info, plan: dict, framing: dict, ass_path: Path, overlays: list, audio: Path,
                 out_path: Path, workdir: Path, log: Log, crf=20, preset=None, broll: list | None = None,
                 scenes: list | None = None):
    preset = preset or os.environ.get("X264_PRESET", "medium")
    # fonts for libass: a local folder name avoids escaping problems in the filter string
    fdir = workdir / "fonts"
    if not fdir.exists():
        shutil.copytree(FONTS_DIR, fdir)
    if Path(ass_path).resolve() != (workdir / "graphics.ass").resolve():
        shutil.copy(ass_path, workdir / "graphics.ass")

    g, last = picture_graph(info, plan, framing)
    inputs = ["-i", src, "-i", audio]
    # widget scenes (widgets.py) and optional b-roll: full-screen clips under the captions/graphics
    broll = list(scenes or []) + list(broll or [])
    for k, b in enumerate(broll or []):
        idx = 2 + k
        d = max(0.4, b["end"] - b["start"])
        inputs += ["-t", f"{d + 0.05:.3f}", "-i", b["path"]]
        if b.get("scene"):  # already 1080x1920 and frame-exact: no fades
            g.append(f"[{idx}:v]setsar=1,setpts=PTS-STARTPTS+{b['start']:.5f}/TB[br{k}]")
            g.append(f"[{last}][br{k}]overlay=0:0:eof_action=pass:"
                     f"enable='{_between_sum([(b['start'], b['end'])])}'[bv{k}]")
            last = f"bv{k}"
            continue
        g.append(f"[{idx}:v]fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,"
                 f"format=rgba,fade=t=in:st=0:d=0.2:alpha=1,fade=t=out:st={max(0, d - 0.2):.3f}:d=0.2:alpha=1,"
                 f"setpts=PTS-STARTPTS+{b['start']:.3f}/TB[br{k}]")
        g.append(f"[{last}][br{k}]overlay=0:0:eof_action=pass:enable='between(t,{b['start']:.3f},{b['end']:.3f})'"
                 f"[bv{k}]")
        last = f"bv{k}"
    g.append(f"[{last}]ass=graphics.ass:fontsdir=fonts[gfx]")
    last = "gfx"
    first_overlay = 2 + len(broll or [])
    for k, o in enumerate(overlays):
        idx = k + first_overlay
        dur = max(0.2, o["end"] - o["start"])
        inputs += ["-loop", "1", "-framerate", str(FPS), "-t", f"{dur:.3f}", "-i", o["png"]]
        S = int(o["size"])
        if o.get("pop"):
            # pop: 0.55 -> 1.12 in 90 ms, settle to 1.0 by 170 ms, fade out the last 150 ms
            sc = (f"scale=w='{S}*if(lt(t,0.09),0.55+0.57*t/0.09,if(lt(t,0.17),1.12-0.12*(t-0.09)/0.08,1))'"
                  f":h=-1:eval=frame")
            fade = f",fade=t=out:st={max(0, dur - 0.15):.3f}:d=0.15:alpha=1"
        else:
            sc = f"scale={S}:-1"
            fade = f",fade=t=out:st={max(0, dur - 0.15):.3f}:d=0.15:alpha=1"
        g.append(f"[{idx}:v]format=rgba,{sc}{fade},setpts=PTS-STARTPTS+{o['start']:.3f}/TB[e{k}]")
        g.append(f"[{last}][e{k}]overlay=x='{o['cx']:.1f}-overlay_w/2':y='{o['cy']:.1f}-overlay_h/2':"
                 f"eof_action=pass:enable='between(t,{o['start']:.3f},{o['end']:.3f})'[o{k}]")
        last = f"o{k}"
    g.append(f"[{last}]format=yuv420p[vout]")
    fc = ";".join(g)
    (workdir / "filter_complex.txt").write_text(fc.replace(";", ";\n"), encoding="utf-8")
    dur = plan["out_duration"]
    ffmpeg([*inputs, "-filter_complex", fc, "-map", "[vout]", "-map", "1:a", "-t", f"{dur:.3f}",
            "-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-profile:v", "high", "-level", "4.1",
            "-pix_fmt", "yuv420p", "-r", str(FPS), "-g", str(FPS * 2), "-c:a", "aac", "-b:a", "160k",
            "-ar", "48000", "-ac", "2", "-movflags", "+faststart", out_path], cwd=workdir)


def make_small(src: Path, out: Path, duration: float, workdir: Path, log: Log, limit_bytes=24_000_000) -> dict:
    """<= 24 MB copy for the HighLevel 25 MB file limit (2-pass x264)."""
    size = src.stat().st_size
    if size <= limit_bytes:
        shutil.copy(src, out)
        return {"method": "copy", "bytes": size}
    audio_k = 128
    target_k = int(limit_bytes * 8 * 0.95 / duration / 1000) - audio_k
    target_k = max(250, min(target_k, 8000))
    log(f"24 MB version: target video bitrate {target_k} kb/s")
    common = ["-c:v", "libx264", "-preset", "medium", "-b:v", f"{target_k}k", "-maxrate", f"{int(target_k * 1.5)}k",
              "-bufsize", f"{target_k * 2}k", "-profile:v", "high", "-pix_fmt", "yuv420p"]
    plog = str(workdir / "x264pass")
    ffmpeg(["-i", src, *common, "-pass", "1", "-passlogfile", plog, "-an", "-f", "mp4", os.devnull], cwd=workdir)
    ffmpeg(["-i", src, *common, "-pass", "2", "-passlogfile", plog, "-c:a", "aac", "-b:a", f"{audio_k}k",
            "-ar", "48000", "-movflags", "+faststart", out], cwd=workdir)
    b = out.stat().st_size
    if b > limit_bytes:  # rare overshoot: one more try at 85 %
        return make_small_retry(src, out, duration, workdir, log, limit_bytes, int(target_k * 0.85))
    return {"method": "2pass", "bytes": b, "video_kbps": target_k}


def make_small_retry(src, out, duration, workdir, log, limit_bytes, k):
    ffmpeg(["-i", src, "-c:v", "libx264", "-preset", "medium", "-b:v", f"{k}k", "-maxrate", f"{k}k",
            "-bufsize", f"{k}k", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart",
            out], cwd=workdir)
    return {"method": "cbr-retry", "bytes": out.stat().st_size, "video_kbps": k}


def make_cover(video: Path, out: Path, t: float = 1.0):
    ffmpeg(["-ss", f"{t:.2f}", "-i", video, "-frames:v", "1", "-q:v", "2", out])

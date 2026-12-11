"""Shared helpers: ffmpeg discovery, probing, logging, step tracking."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FONTS_DIR = ROOT / "fonts"
EMOJI_DIR = ROOT / "assets" / "emoji"
MODELS_DIR = Path(os.environ.get("MODEL_DIR") or (ROOT / "models"))

W, H, FPS = 1080, 1920, 30


class Log:
    """Prints timestamped lines and keeps a list of finished steps for result.json."""

    def __init__(self):
        self.t0 = time.time()
        self.steps: list[dict] = []
        self.notes: list[str] = []

    def __call__(self, msg: str):
        print(f"[{time.time() - self.t0:7.1f}s] {msg}", flush=True)

    def note(self, msg: str):
        self.notes.append(msg)
        self(f"NOTE: {msg}")

    def step(self, name: str):
        return _Step(self, name)


class _Step:
    def __init__(self, log: Log, name: str):
        self.log, self.name = log, name

    def __enter__(self):
        self.t = time.time()
        self.log(f"--> {self.name}")
        return self

    def __exit__(self, et, ev, tb):
        dt = round(time.time() - self.t, 1)
        ok = et is None
        self.log.steps.append({"step": self.name, "ok": ok, "seconds": dt,
                               **({} if ok else {"error": f"{et.__name__}: {ev}"})})
        self.log(f"<-- {self.name} {'ok' if ok else 'FAILED'} ({dt}s)")
        return False


def _has_libass(exe: str) -> bool:
    try:
        out = subprocess.run([exe, "-hide_banner", "-filters"], capture_output=True, text=True, timeout=30).stdout
        return bool(re.search(r"^\s*\S+\s+ass\s", out, re.M))
    except Exception:
        return False


_FFMPEG = None


def ffmpeg_exe() -> str:
    """FFMPEG env -> system ffmpeg (with libass) -> imageio-ffmpeg's static binary."""
    global _FFMPEG
    if _FFMPEG:
        return _FFMPEG
    cands = []
    if os.environ.get("FFMPEG"):
        cands.append(os.environ["FFMPEG"])
    if shutil.which("ffmpeg"):
        cands.append(shutil.which("ffmpeg"))
    try:
        import imageio_ffmpeg  # type: ignore
        cands.append(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception:
        pass
    for c in cands:
        if c and _has_libass(c):
            _FFMPEG = c
            return c
    raise RuntimeError("No ffmpeg with libass found. Run setup.sh (apt ffmpeg or pip imageio-ffmpeg) "
                       "or set FFMPEG=/path/to/ffmpeg.")


def run(args: list, cwd=None, log: Log | None = None, check=True, timeout=None) -> subprocess.CompletedProcess:
    args = [str(a) for a in args]
    p = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    if check and p.returncode != 0:
        tail = "\n".join(p.stderr.strip().splitlines()[-25:])
        raise RuntimeError(f"command failed ({p.returncode}): {' '.join(args[:6])} ...\n{tail}")
    return p


def ffmpeg(args: list, cwd=None, log=None, check=True, timeout=None):
    return run([ffmpeg_exe(), "-hide_banner", "-nostdin", "-y", *args], cwd=cwd, log=log, check=check,
               timeout=timeout)


def probe(path: str | Path) -> dict:
    """Parse `ffmpeg -i` output (works without ffprobe)."""
    p = run([ffmpeg_exe(), "-hide_banner", "-i", str(path)], check=False)
    err = p.stderr
    info = {"duration": 0.0, "width": 0, "height": 0, "fps": 30.0, "has_audio": False, "rotation": 0}
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err)
    if m:
        info["duration"] = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])
    m = re.search(r"Stream #\S+.*Video: .*?(\d{2,5})x(\d{2,5})", err)
    if m:
        info["width"], info["height"] = int(m[1]), int(m[2])
    m = re.search(r"([\d.]+) fps", err)
    if m:
        info["fps"] = float(m[1])
    info["has_audio"] = bool(re.search(r"Stream #\S+.*Audio:", err))
    m = re.search(r"rotation of (-?[\d.]+) degrees", err) or re.search(r"rotate\s*:\s*(-?\d+)", err)
    if m:
        info["rotation"] = int(round(float(m[1]))) % 360
    if info["rotation"] in (90, 270):  # ffmpeg auto-rotates on decode
        info["width"], info["height"] = info["height"], info["width"]
    if not info["width"]:
        raise RuntimeError(f"Input has no video stream or is unreadable: {path}\n{err[-800:]}")
    return info


def write_json(path, data):
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def eprint(*a):
    print(*a, file=sys.stderr, flush=True)

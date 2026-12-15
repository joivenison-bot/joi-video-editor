"""Voice clean-up: makes a phone recording sound clear, close and even.

Chain (the cut audio goes in, a 48 kHz stereo WAV at -14 LUFS comes out):
  1. mono mix (best channel if one side is dead), high-pass 80 Hz (rumble, handling, traffic)
  2. bring the level up to a normal working level (phone clips can be 20 dB too quiet)
  3. RNNoise speech denoiser (assets/models/librnnoise.so), blended so the voice stays natural;
     knocks / clicks between words are turned down where RNNoise hears no voice
  4. EQ from the recording itself: less mud, more presence only when the voice is dull
  5. de-esser (only the sharp "s" moments), one gentle compressor, peak limiter
  6. 2-pass loudness to -14 LUFS / -1.5 dBTP
Anything that fails falls back to the plain ffmpeg chain, and then to loudness only: never blocks the reel.
"""
from __future__ import annotations

import ctypes
import json
import re
import wave
from pathlib import Path

import numpy as np

from common import ROOT, Log, ffmpeg

LIB = ROOT / "assets" / "models" / "librnnoise.so"
SR, FRAME = 48000, 480
WET = (0.88, 1.0)     # share of denoised signal: quiet room (keeps natural air) .. noisy place
GATE_DB = -6.0       # extra turn-down where there is no voice


def _read(path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
        return a.reshape(-1, w.getnchannels())


def _write(path, mono: np.ndarray):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(mono, -1, 1) * 32767).astype(np.int16).tobytes())


def to_mono(st: np.ndarray) -> np.ndarray:
    if st.shape[1] == 1:
        return st[:, 0]
    l, r = st[:, 0], st[:, 1]
    el, er = float(np.mean(l * l)), float(np.mean(r * r))
    if min(el, er) < 0.05 * max(el, er):
        return l if el > er else r
    mix = (l + r) / 2
    return mix if float(np.mean(mix * mix)) > 0.3 * max(el, er) else (l if el > er else r)  # out-of-phase mics


def rnnoise(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """-> (denoised signal, voice probability per 10 ms frame). Same length and timing as x."""
    lib = ctypes.CDLL(str(LIB))
    lib.rnnoise_create.restype = ctypes.c_void_p
    lib.rnnoise_create.argtypes = [ctypes.c_void_p]
    lib.rnnoise_process_frame.restype = ctypes.c_float
    fp = ctypes.POINTER(ctypes.c_float)
    lib.rnnoise_process_frame.argtypes = [ctypes.c_void_p, fp, fp]
    lib.rnnoise_destroy.argtypes = [ctypes.c_void_p]
    st = lib.rnnoise_create(None)
    n = len(x)
    lead = min(SR // 2, n)                       # let it learn the room on a mirrored lead-in
    sig = np.concatenate([x[:lead][::-1], x, np.zeros(FRAME * 4, np.float32)])
    sig = np.pad(sig, (0, -len(sig) % FRAME)).astype(np.float32) * 32768.0
    out, vad = np.empty_like(sig), np.empty(len(sig) // FRAME, np.float32)
    for i in range(len(vad)):
        a = np.ascontiguousarray(sig[i * FRAME:(i + 1) * FRAME])
        b = np.empty(FRAME, np.float32)
        vad[i] = lib.rnnoise_process_frame(st, b.ctypes.data_as(fp), a.ctypes.data_as(fp))
        out[i * FRAME:(i + 1) * FRAME] = b
    lib.rnnoise_destroy(st)
    out /= 32768.0
    # the library delays its output; measure the delay so dry and wet stay in phase
    ref = sig[:min(len(sig), SR * 12)] / 32768.0
    o = out[:len(ref)]
    nfft = 1 << int(np.ceil(np.log2(2 * len(ref))))
    cc = np.fft.irfft(np.fft.rfft(o, nfft) * np.conj(np.fft.rfft(ref, nfft)), nfft)[:FRAME * 4]
    d = int(np.argmax(cc))
    return out[lead + d:lead + d + n], vad[(lead + d) // FRAME:]


def band_db(x: np.ndarray, voiced: np.ndarray, lo: float, hi: float, spec=[None]) -> float:
    f = np.fft.rfftfreq(2048, 1 / SR)
    frames = [x[i * FRAME:i * FRAME + 2048] for i in np.flatnonzero(voiced) if i * FRAME + 2048 <= len(x)][::3]
    if not frames:
        return -99.0
    p = np.mean(np.abs(np.fft.rfft(np.stack(frames) * np.hanning(2048), axis=1)) ** 2, axis=0)
    return 10 * np.log10(float(p[(f >= lo) & (f < hi)].sum()) + 1e-12)


def deess(x: np.ndarray, voiced: np.ndarray) -> tuple[np.ndarray, float]:
    """Hold back "s"/"sh" bursts and clicks: the 4.5-16 kHz band may not be louder than the voice body - 6 dB.
    Only those moments are turned down (short STFT frames), the rest of the sound is untouched."""
    N, hop = 1024, 256
    win = np.hanning(N + 1)[:-1].astype(np.float32)
    pad = np.pad(x, (N, N + hop))
    cnt = (len(pad) - N) // hop
    f = np.fft.rfftfreq(N, 1 / SR)
    hi, lo = (f >= 4500) & (f < 16000), (f >= 200) & (f < 3500)
    idx = np.arange(N)[None, :] + hop * np.arange(cnt)[:, None]
    S = np.fft.rfft(pad[idx] * win, axis=1)
    h = 10 * np.log10((np.abs(S[:, hi]) ** 2).sum(1) + 1e-9)
    b = 10 * np.log10((np.abs(S[:, lo]) ** 2).sum(1) + 1e-9)
    at = np.clip(((np.arange(cnt) * hop - N // 2) // FRAME), 0, len(voiced) - 1)
    v = voiced[at]
    limit = float(np.percentile(b[v], 60)) - 6 if v.any() else 99.0
    over = np.clip(h - limit, 0, 24)
    over = np.maximum.reduce([over, np.roll(over, 1) * 0.6, np.roll(over, -1) * 0.6])
    shape = np.clip((f - 3500) / 1500, 0, 1)[None, :]
    S *= 10 ** (-(over[:, None] * shape) / 20)
    y = np.zeros(len(pad) + N, np.float32)
    norm = np.zeros_like(y)
    frames = np.fft.irfft(S, N, axis=1).astype(np.float32) * win
    for i in range(cnt):
        y[i * hop:i * hop + N] += frames[i]
        norm[i * hop:i * hop + N] += win * win
    y /= np.maximum(norm, 1e-3)
    return y[N:N + len(x)], round(float(over.max()), 1)


def silences(vad: np.ndarray, min_len: float = 0.35) -> list[list[float]]:
    """Stretches (seconds) where nobody speaks."""
    v = np.convolve(np.pad(vad, 2, mode="edge"), np.ones(5) / 5, "valid") > 0.3
    out, a = [], None
    for i, on in enumerate(list(v) + [True]):
        if not on and a is None:
            a = i
        elif on and a is not None:
            if (i - a) * 0.01 >= min_len:
                out.append([round(a * 0.01, 3), round(i * 0.01, 3)])
            a = None
    return out


def smooth_gate(voice: np.ndarray, n: int) -> np.ndarray:
    """Per-sample gain: 1 around speech (80 ms before, 200 ms after), GATE_DB in between, soft ramps."""
    v = voice > 0.45
    keep = v.copy()
    for k in range(1, 9):
        keep[:-k] |= v[k:]
    for k in range(1, 21):
        keep[k:] |= v[:-k]
    g = np.where(keep, 1.0, 10 ** (GATE_DB / 20)).astype(np.float32)
    g = np.convolve(np.pad(g, 4, mode="edge"), np.hanning(11)[1:-1] / np.hanning(11).sum(), "valid")
    t = np.arange(n) / FRAME
    return np.interp(t, np.arange(len(g)) + 0.5, g).astype(np.float32)


def measure(path) -> dict | None:
    p = ffmpeg(["-i", path, "-af", "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"], check=False)
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", p.stderr, re.S)
    return json.loads(m.group(0)) if m else None


def loudness(src: Path, dst: Path, pre: str = ""):
    """2-pass loudness to -14 LUFS, stereo 48 kHz."""
    if pre:
        mid = src.with_name("voice_mix.wav")
        ffmpeg(["-i", src, "-af", pre, "-ar", "48000", "-c:a", "pcm_s16le", mid])
        src = mid
    st = measure(src)
    if st and float(st["input_i"]) > -60:
        gain = -14.0 - float(st["input_i"])
        af = f"volume={gain:.2f}dB,alimiter=limit=0.84:attack=3:release=60:level=disabled"
        out1 = dst.with_name("voice_l1.wav")
        ffmpeg(["-i", src, "-af", af, "-ar", "48000", "-c:a", "pcm_s16le", out1])
        st2 = measure(out1)                      # the limiter eats a little level: correct once
        if st2 and abs(-14.0 - float(st2["input_i"])) > 0.3:
            gain += -14.0 - float(st2["input_i"])
            af = f"volume={gain:.2f}dB,alimiter=limit=0.84:attack=3:release=60:level=disabled"
    else:
        af = "anull"
    ffmpeg(["-i", src, "-af", af, "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", dst])


def clean(raw: Path, dst: Path, workdir: Path, log: Log) -> dict:
    """raw (48 kHz s16 WAV) -> dst. Returns a small report for result.json."""
    info: dict = {"engine": "rnnoise"}
    try:
        hp = workdir / "voice_hp.wav"
        ffmpeg(["-i", raw, "-af", "highpass=f=80:poles=2", "-ar", str(SR), "-c:a", "pcm_s16le", hp])
        x = to_mono(_read(hp))
        loud = np.percentile(np.abs(x), 99.5)
        g0 = float(np.clip(0.35 / max(loud, 1e-5), 0.25, 60))
        x = np.clip(x * g0, -1, 1)
        den, vad = rnnoise(x)
        n = len(den)
        voiced = vad[:n // FRAME] > 0.6
        info["voice_share"] = round(float(voiced.mean()), 2)
        if voiced.mean() < 0.08:                 # music / no speech: do not touch the sound
            info["engine"] = "loudness only (hardly any speech)"
            loudness(raw, dst)
            return info
        pf = lambda s: 10 * np.log10(np.mean(s[:n // FRAME * FRAME].reshape(-1, FRAME) ** 2, axis=1) + 1e-10)
        quiet = vad[:n // FRAME] < 0.2
        snr = float(np.median(pf(x[:n])[voiced]) - np.median(pf(x[:n])[quiet])) if quiet.any() else 25.0
        wet = WET[1] - (WET[1] - WET[0]) * float(np.clip((snr - 18) / 12, 0, 1))
        info["denoise"] = round(wet, 2)
        y = wet * den + (1 - wet) * x[:n]
        y *= smooth_gate(vad, n)
        info["silences"] = silences(vad[:n // FRAME])
        if quiet.any():
            after = float(np.median(pf(y)[voiced]) - np.median(pf(y)[quiet]))
            info["voice_over_noise_db"] = [round(snr, 1), round(after, 1)]
        # EQ decided from the voice itself (relative to the 300-1000 Hz body)
        body = band_db(y, voiced, 300, 1000)
        mud = band_db(y, voiced, 150, 300) - body
        pres = band_db(y, voiced, 2000, 5000) - body
        cut = float(np.clip((mud - 1.0) * 0.5, 0, 4))
        lift = float(np.clip((-15.0 - pres) * 0.5, 0, 6))
        y, info["deess_max_db"] = deess(y, voiced)
        tone = workdir / "voice_den.wav"
        _write(tone, y * 0.9)
        info["eq"] = {"mud_cut_db": round(cut, 1), "presence_db": round(lift, 1)}
        chain = [f"equalizer=f=230:t=q:w=1.0:g={-cut:.1f}", f"equalizer=f=3200:t=q:w=0.8:g={lift:.1f}",
                 "acompressor=threshold=-24dB:ratio=1.5:attack=15:release=180:makeup=1.3:knee=6"]
        loudness(tone, dst, ",".join(chain))
        return info
    except Exception as e:  # noqa: BLE001
        log.note(f"voice: smart clean-up failed ({type(e).__name__}: {e}), using the basic one")
    info = {"engine": "ffmpeg basic"}
    try:
        loudness(raw, dst, "highpass=f=80,dynaudnorm=f=250:g=15:m=20,afftdn=nr=14:nf=-35:tn=1,"
                           "equalizer=f=3200:t=q:w=0.8:g=2,acompressor=threshold=-20dB:ratio=2.5:attack=8:release=140")
    except Exception as e:  # noqa: BLE001
        log.note(f"voice: basic clean-up failed too ({type(e).__name__}), loudness only")
        info = {"engine": "loudness only"}
        loudness(raw, dst)
    return info

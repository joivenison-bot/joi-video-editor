"""Word-level transcript.

Mode "whisper": faster-whisper with word timestamps. Model chain small -> base -> tiny (int8, CPU).
  For each model: a local folder first (MODEL_DIR, ./models), then the Hugging Face cache, then a download.
Mode "script":  no speech model available -> the job's script text is split into words and spread over the
  speech parts found by ffmpeg silencedetect, so captions ALWAYS appear (timing is approximate).
Mode "none":    no model and no script text -> no captions.

Each word: {"w": text, "s": start_sec, "e": end_sec, "p": probability}
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from common import MODELS_DIR, ROOT, Log, ffmpeg

DEFAULT_CHAIN = ["small", "base", "tiny"]
VOCAB_PROMPT = ("Joi Hunt, attorney. LLC, EIN, bankable, business funding, business credit, "
                "See You At The Bank.")


def extract_audio(src, wav, log: Log):
    ffmpeg(["-i", src, "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", wav])


# ---------------------------------------------------------------- whisper
def _local_model_dirs(name: str) -> list[Path]:
    out = []
    env = os.environ.get("MODEL_DIR")
    if env and (Path(env) / "model.bin").exists():  # MODEL_DIR points straight at a model folder
        out.append(Path(env))
    for b in dict.fromkeys([MODELS_DIR, ROOT / "models"]):
        for c in (b / f"faster-whisper-{name}", b / name):
            if (c / "model.bin").exists() and c not in out:
                out.append(c)
    return out


def load_model(log: Log):
    """Return (WhisperModel, name) or (None, reason)."""
    try:
        from faster_whisper import WhisperModel  # type: ignore
    except Exception as e:  # package missing
        return None, f"faster-whisper not installed ({e})"
    chain = [m.strip() for m in os.environ.get("WHISPER_MODELS", ",".join(DEFAULT_CHAIN)).split(",") if m.strip()]
    no_dl = os.environ.get("NO_DOWNLOAD") == "1"
    errors = []
    kw = dict(device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 4)
    # pass 0: the better model, if only a smaller one is on disk (1 try; needs huggingface.co)
    on_disk = [n for n in chain if any(MODELS_DIR.glob(f"models--*whisper-{n}/snapshots/*/model.bin"))
               or _local_model_dirs(n)]
    if not no_dl and chain and chain[0] not in on_disk:
        try:
            log(f"whisper: getting the better model {chain[0]}")
            MODELS_DIR.mkdir(parents=True, exist_ok=True)
            return WhisperModel(chain[0], download_root=str(MODELS_DIR), **kw), f"{chain[0]} (downloaded)"
        except Exception as e:
            errors.append(f"download {chain[0]}: {type(e).__name__}")
    # pass 1: anything already on disk (fast, no network)
    for name in chain:
        for d in _local_model_dirs(name):
            try:
                log(f"whisper: loading local model {d}")
                return WhisperModel(str(d), **kw), f"{name} (local {d})"
            except Exception as e:
                errors.append(f"{d}: {e}")
        for root in (str(MODELS_DIR), None):
            try:
                m = WhisperModel(name, download_root=root, local_files_only=True, **kw)
                log(f"whisper: loaded cached model {name} ({root or 'HF cache'})")
                return m, f"{name} (cache)"
            except Exception as e:
                errors.append(f"{name} cache {root}: {type(e).__name__}")
    # pass 2: download, smallest-useful first after the preferred one
    if not no_dl:
        for name in chain:
            for attempt in (1, 2):
                try:
                    log(f"whisper: downloading model {name} (attempt {attempt}) into {MODELS_DIR}")
                    MODELS_DIR.mkdir(parents=True, exist_ok=True)
                    m = WhisperModel(name, download_root=str(MODELS_DIR), **kw)
                    return m, f"{name} (downloaded)"
                except Exception as e:
                    errors.append(f"download {name}#{attempt}: {type(e).__name__}: {str(e)[:160]}")
    log("whisper: no model available -> " + " | ".join(errors[-4:]))
    return None, "no speech model could be loaded or downloaded"


def whisper_words(wav, log: Log, language="en", vocab: str = ""):
    model, name = load_model(log)
    if model is None:
        return None, name
    import wave

    import numpy as np
    with wave.open(str(wav), "rb") as wf:  # 16 kHz mono s16 from extract_audio (avoids PyAV entirely)
        audio = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    segs, info = model.transcribe(audio, language=language or None, word_timestamps=True, vad_filter=True,
                                  vad_parameters={"min_silence_duration_ms": 300}, beam_size=5,
                                  initial_prompt=(VOCAB_PROMPT + " " + vocab).strip(), condition_on_previous_text=False)
    words = []
    for seg in segs:
        for w in seg.words or []:
            t = w.word.strip()
            if t and words and t[0] in "'’" and w.start - words[-1]["e"] < 0.3:
                words[-1]["w"] += t  # whisper splits "y'all" -> "y" + "'all"
                words[-1]["e"] = round(max(w.end, words[-1]["e"]), 3)
                continue
            if t:
                words.append({"w": t, "s": round(w.start, 3), "e": round(max(w.end, w.start + 0.05), 3),
                              "p": round(w.probability, 3)})
    return words, name


# ---------------------------------------------------------------- script alignment fallback
def speech_segments(src, duration, noise_db=-32, min_sil=0.30):
    p = ffmpeg(["-i", src, "-vn", "-af", f"silencedetect=noise={noise_db}dB:d={min_sil}", "-f", "null", "-"],
               check=False)
    starts = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", p.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", p.stderr)]
    sil = []
    for i, s in enumerate(starts):
        e = ends[i] if i < len(ends) else duration
        sil.append((max(0.0, s), min(duration, e)))
    speech, t = [], 0.0
    for s, e in sil:
        if s - t > 0.15:
            speech.append((t, s))
        t = max(t, e)
    if duration - t > 0.15:
        speech.append((t, duration))
    return speech or [(0.0, duration)]


def script_text_from_job(job: dict) -> str:
    if job.get("script"):
        return str(job["script"])
    parts = []
    for b in job.get("scriptBeats") or []:
        if isinstance(b, str):
            parts.append(re.sub(r"^\s*(HOOK|BEAT \d+|CTA)\s*[—:-]\s*", "", b, flags=re.I))
        elif isinstance(b, dict):
            parts.append(str(b.get("say") or b.get("text") or b.get("script") or ""))
    return " ".join(p for p in parts if p)


def script_align(src, script: str, duration: float, log: Log):
    tokens = [t for t in re.split(r"\s+", re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", script)) if t]
    tokens = [t for t in tokens if re.search(r"\w", t)]
    if not tokens:
        return []
    speech = speech_segments(src, duration)
    total = sum(e - s for s, e in speech)
    weights = [len(re.sub(r"\W", "", t)) + 2 for t in tokens]
    wsum = sum(weights)
    words, si, used = [], 0, 0.0  # used = seconds consumed inside speech[si]
    for tok, wt in zip(tokens, weights):
        dur = wt / wsum * total
        while si < len(speech) - 1 and used + dur * 0.5 > (speech[si][1] - speech[si][0]):
            si, used = si + 1, 0.0  # word would straddle a pause: start it in the next speech part
        s = speech[si][0] + used
        e = min(speech[si][1], s + dur)
        words.append({"w": tok, "s": round(s, 3), "e": round(max(e, s + 0.08), 3), "p": 0.0})
        used += dur
    log(f"script-align: {len(tokens)} words over {len(speech)} speech parts ({total:.1f}s of speech)")
    return words


def vocab_from_job(job: dict) -> str:
    """Names and numbers from the script (only as spelling help for the speech model, never as captions)."""
    seen = []
    for m in re.findall(r"\b(?:[A-Z][A-Za-z&]*[A-Z][A-Za-z&]*|\d[\d,.]*[+%]?)\b", script_text_from_job(job)):
        if m not in seen and len(m) > 1:
            seen.append(m)
    return ", ".join(seen[:15])


# ---------------------------------------------------------------- entry
def transcribe(src, job: dict, workdir: Path, duration: float, log: Log, force_mode: str = "auto") -> dict:
    wav = workdir / "speech16k.wav"
    extract_audio(src, wav, log)
    reason = ""
    if force_mode in ("auto", "whisper"):
        try:
            words, name = whisper_words(wav, log, language=job.get("language", "en"),
                                        vocab=vocab_from_job(job))
        except Exception as e:  # never let the speech model kill the job
            words, name = None, f"whisper crashed: {type(e).__name__}: {str(e)[:200]}"
            log(name)
        if words:
            return {"mode": "whisper", "model": name, "words": words}
        reason = name if words is None else "whisper heard no words"
        if force_mode == "whisper":
            raise RuntimeError(f"whisper mode forced but failed: {reason}")
    script = script_text_from_job(job)
    if force_mode in ("auto", "script") and script.strip():
        words = script_align(wav, script, duration, log)
        if words:
            return {"mode": "script", "model": None, "reason": reason or "forced", "words": words}
    return {"mode": "none", "model": None, "reason": reason or "no script text", "words": []}

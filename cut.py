"""Cut plan: trim before the first word, remove pauses > 0.35 s (0.10 s padding), drop fillers and
immediate repeats (false starts), end 1.2 s after the last word. All boundaries snap to the 30 fps frame
grid so video (select) and audio (atrim) stay in sync. Returns segments in source time, words in the new
timeline, and "shots" (segment pieces) with the T1 zoom pattern 1.00 / 1.18.
"""
from __future__ import annotations

import re

from common import FPS

PAUSE_MAX = 0.35
PAD = 0.10
FIRST_PAD = 0.06
TAIL = 1.2
FILLERS = {"um", "uh", "umm", "uhh", "uhm", "erm", "er", "hmm", "mm", "mmm", "ah", "eh"}
LIKE_OK_BEFORE = {"i", "you", "we", "they", "he", "she", "it", "would", "dont", "didnt", "feel", "feels", "felt",
                  "look", "looks", "looked", "something", "anything", "nothing", "more", "sound", "sounds",
                  "seem", "seems", "just", "be", "is", "was", "are", "really", "not", "do", "does", "did",
                  "id", "youd", "wed", "theyd", "people", "businesses", "things", "stuff", "exactly"}
PUNCH = {"denied", "unbankable", "never", "rejected", "declined", "broke"}


def norm(w: str) -> str:
    return re.sub(r"[^a-z0-9$%]", "", w.lower().replace("’", "'").replace("'", ""))


def snap(t: float) -> float:
    return round(round(t * FPS) / FPS, 6)


def mark_drops(words: list[dict]) -> list[bool]:
    """True = drop this word (filler or false start)."""
    n = len(words)
    drop = [False] * n
    for i, w in enumerate(words):
        t = norm(w["w"])
        if not t and not re.search(r"\w", w["w"]):
            drop[i] = True
        elif t in FILLERS:
            drop[i] = True
        elif t == "like":
            prev = norm(words[i - 1]["w"]) if i else ""
            comma = w["w"].rstrip().endswith(",") or (i and words[i - 1]["w"].rstrip().endswith(","))
            gap_b = w["s"] - words[i - 1]["e"] if i else 1
            gap_a = words[i + 1]["s"] - w["e"] if i + 1 < n else 1
            standalone = comma or (gap_b > 0.25 and gap_a > 0.25)
            if standalone and prev not in LIKE_OK_BEFORE:
                drop[i] = True
    # immediate repeats of 1-3 words ("I I", "the the", "you need to you need to") -> drop the first copy
    i = 0
    toks = [norm(w["w"]) for w in words]
    while i < n:
        for k in (9, 8, 7, 6, 5, 4, 3, 2, 1):  # 4+ words = a retake ("we will select 10 top ... we will select ...")
            if i + 2 * k <= n and all(toks[i + j] and toks[i + j] == toks[i + k + j] for j in range(k)) \
                    and words[i + k - 1]["w"].rstrip()[-1:] not in ".?!" \
                    and words[i + k]["s"] - words[i + k - 1]["e"] < (4.0 if k >= 4 else 1.0):
                if k == 1 and toks[i] in {"no", "very", "so", "really", "bye", "go", "ha", "yes"}:
                    continue  # deliberate repetition
                for j in range(k):
                    drop[i + j] = True
                i += k - 1
                break
        i += 1
    return drop


def tighten(words: list[dict], silences: list) -> list[dict]:
    """Speech models stretch a word over the pause next to it, which hides the pause and freezes the caption.
    Pull every word back onto the part where a voice is really heard."""
    out = []
    for w in words:
        s, e = w["s"], w["e"]
        parts, t = [], s
        for a, b in silences:
            if b <= s or a >= e:
                continue
            if a - t > 0.04:
                parts.append((t, a))
            t = max(t, b)
        if e - t > 0.04:
            parts.append((t, e))
        if parts and (len(parts) > 1 or parts[0] != (s, e)):
            s, e = max(parts, key=lambda p: p[1] - p[0])
        out.append({**w, "s": round(s, 3), "e": round(e, 3)})
    return out


def carve(segs, silences, words):
    """Remove voice-free stretches that are still inside a segment (never one that holds a clearly heard word)."""
    for a, b in silences:
        a, b = a + PAD, b - PAD
        if b - a < 0.20 or any(w.get("p", 0) >= 0.5 and a < (w["s"] + w["e"]) / 2 < b for w in words):
            continue
        new = []
        for s, e in segs:
            if b <= s or a >= e:
                new.append((s, e))
                continue
            if a - s > 0.12:
                new.append((s, a))
            if e - b > 0.12:
                new.append((b, e))
        segs = new or segs
    return segs


def plan_cuts(words: list[dict], duration: float, template: str = "T1", silences: list | None = None) -> dict:
    silences = silences or []
    words = tighten(words, silences)
    if not words:
        segs = [(0.0, snap(duration))]
        return {"segments": segs, "words": [], "dropped": [], "shots": _shots(segs, [], template),
                "out_duration": segs[0][1], "max_gap": 0.0}
    drop = mark_drops(words)
    kept = [dict(w) for w, d in zip(words, drop) if not d]
    dropped = [w["w"] for w, d in zip(words, drop) if d]
    # where a filler was removed between two kept words, force a cut even if the gap is short
    forced = set()
    ki = -1
    for i, w in enumerate(words):
        if drop[i]:
            if ki >= 0:
                forced.add(ki)
        else:
            ki += 1
    segs = []
    start = max(0.0, kept[0]["s"] - FIRST_PAD)
    for i, w in enumerate(kept):
        last = i == len(kept) - 1
        if last:
            segs.append((start, min(duration, w["e"] + TAIL)))
            break
        nxt = kept[i + 1]
        gap = nxt["s"] - w["e"]
        if gap > PAUSE_MAX or (i in forced and gap > 0.04):
            pad = PAD if gap > PAUSE_MAX else min(PAD, gap / 2 - 0.01)
            segs.append((start, w["e"] + pad))
            start = nxt["s"] - pad
    tail_end = segs[-1][1]
    segs = carve(segs, [x for x in silences if x[1] < kept[-1]["e"]], kept)
    segs[-1] = (segs[-1][0], max(segs[-1][1], min(tail_end, duration)))
    # snap + merge
    snapped = []
    for a, b in segs:
        a, b = snap(a), snap(b)
        if b - a < 1 / FPS:
            continue
        if snapped and a <= snapped[-1][1] + 1e-6:
            snapped[-1] = (snapped[-1][0], max(b, snapped[-1][1]))
        else:
            snapped.append((a, b))
    # remap words to the new timeline
    offs, acc = [], 0.0
    for a, b in snapped:
        offs.append(acc)
        acc += b - a
    out_words = []
    for w in kept:
        mid = (w["s"] + w["e"]) / 2
        for (a, b), off in zip(snapped, offs):
            if a - 0.02 <= mid <= b + 0.02:
                s = max(a, w["s"]) - a + off
                e = min(b, w["e"]) - a + off
                out_words.append({**w, "s": round(s, 3), "e": round(max(e, s + 0.05), 3), "src_s": w["s"]})
                break
    max_gap = max((out_words[i + 1]["s"] - out_words[i]["e"] for i in range(len(out_words) - 1)), default=0.0)
    return {"segments": snapped, "words": out_words, "dropped": dropped,
            "shots": _shots(snapped, out_words, template), "out_duration": round(acc, 3),
            "max_gap": round(max_gap, 3)}


def _shots(segs, out_words, template):
    """Split segments into shots (new-timeline intervals). Long segments are split on a word start every
    ~3 s so the zoom can change ("punch-in" without a cut). T1 zoom: 1.00, 1.00, 1.18, 1.18, ...; a shot that
    starts on a punch word is always 1.18."""
    bounds, acc = [], 0.0
    for a, b in segs:
        bounds.append((acc, acc + (b - a)))
        acc += b - a
    starts = [w["s"] for w in out_words]
    pieces = []
    for s0, s1 in bounds:
        cur = s0
        while s1 - cur > 4.2:
            target = cur + 3.0
            cands = [t for t in starts if cur + 2.0 <= t <= min(cur + 4.0, s1 - 1.2)]
            if not cands:
                break
            t = snap(min(cands, key=lambda x: abs(x - target)))
            pieces.append((cur, t))
            cur = t
        pieces.append((cur, s1))
    shots, cur_z, since = [], 1.0, 0.0
    for i, (a, b) in enumerate(pieces):
        z = 1.0
        if template.upper().startswith("T1"):
            z = 1.18 if (i // 2) % 2 == 1 else 1.0
            first = next((w for w in out_words if a - 0.05 <= w["s"] < b), None)
            if first and norm(first["w"]) in PUNCH:
                z = 1.18
        elif template.upper().startswith("T2"):
            # soft punch-in that hides the jump cuts; held for at least 2 s so it never flickers
            z = cur_z
            if i and a - since >= 2.0:
                z = 1.0 if cur_z > 1 else 1.1
            if z != cur_z:
                cur_z, since = z, a
        shots.append({"start": round(a, 4), "end": round(b, 4), "zoom": z})
    return shots

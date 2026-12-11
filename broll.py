"""B-roll inserts (optional): place a few short full-screen clips (e.g. made with Higgsfield) on the edited timeline.

Input file (--broll): {"clips": [{"file": "b1.mp4", "keywords": ["money", "cash"]}, ...]}
(file paths may be relative to the JSON file). Each clip is shown full-screen for SHOW seconds, starting on the first
spoken word that matches one of its keywords (after the hook, not too close to the end, never overlapping another
clip). Clips with no keyword hit go into the largest free gaps. Captions and graphics stay on top.
Anything wrong (missing file, bad JSON, no room) -> that clip is skipped and noted; the reel is never blocked.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from common import Log, probe

SHOW = 2.6        # seconds on screen per clip
HOOK_END = 3.4    # keep the hook box clear
TAIL = 2.5        # keep the last seconds clear (CTA)
GAP = 1.2         # min talking-head time between two clips
MAX_SHARE = 0.45  # never cover more than this share of the reel


def _norm(t: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (t or "").lower())


def _hit(word: str, keys: list[str]) -> bool:
    w = _norm(word)
    if len(w) < 3:
        return False
    for k in keys:
        k = _norm(k)
        if k and (w == k or (len(k) >= 4 and (w.startswith(k) or k.startswith(w) and len(w) >= 4))):
            return True
    return False


def plan(broll_json, words: list[dict], out_duration: float, log: Log) -> list[dict]:
    """Returns [{"path", "start", "end", "keyword", "how"}] on the OUTPUT timeline."""
    p = Path(broll_json)
    data = json.loads(p.read_text(encoding="utf-8"))
    clips = data.get("clips") or []
    lo, hi = HOOK_END, out_duration - TAIL
    if hi - lo < SHOW + 1:
        log.note("b-roll: reel too short, no b-roll")
        return []
    budget = int(out_duration * MAX_SHARE // SHOW)
    taken: list[tuple[float, float]] = []

    def free(a, b):
        return a >= lo and b <= hi and all(b + GAP <= x or a >= y + GAP for x, y in taken)

    placed, waiting = [], []
    for c in clips:
        f = Path(c.get("file", ""))
        f = f if f.is_absolute() else (p.parent / f)
        try:
            info = probe(str(f))
            if info["duration"] < 1.0:
                raise ValueError("clip shorter than 1 s")
        except Exception as e:  # noqa: BLE001
            log.note(f"b-roll: skipped {f.name} ({type(e).__name__}: {e})")
            continue
        show = min(SHOW, info["duration"] - 0.1)
        keys = [str(k) for k in (c.get("keywords") or []) if str(k).strip()]
        spot = None
        for w in words:
            if _hit(w.get("w", ""), keys) and free(w["s"], w["s"] + show):
                spot = (w["s"], w["s"] + show, w.get("w", ""), "keyword")
                break
        if spot:
            placed.append({"path": str(f.resolve()), "start": round(spot[0], 3), "end": round(spot[1], 3),
                           "keyword": spot[2], "how": spot[3]})
            taken.append((spot[0], spot[1]))
        else:
            waiting.append((f, show))
    for f, show in waiting:  # no keyword hit: middle of the largest free gap
        edges = sorted([(lo - GAP, lo - GAP)] + taken + [(hi + GAP, hi + GAP)])
        best = max(((edges[i][1] + GAP, edges[i + 1][0] - GAP) for i in range(len(edges) - 1)),
                   key=lambda g: g[1] - g[0])
        if best[1] - best[0] < show:
            log.note(f"b-roll: no room for {f.name}")
            continue
        a = (best[0] + best[1] - show) / 2
        # start on a word boundary if one is close
        near = [w["s"] for w in words if abs(w["s"] - a) < 0.6 and free(w["s"], w["s"] + show)]
        a = near[0] if near else a
        placed.append({"path": str(f.resolve()), "start": round(a, 3), "end": round(a + show, 3),
                       "keyword": "", "how": "gap"})
        taken.append((a, a + show))
    placed.sort(key=lambda x: x["start"])
    if len(placed) > budget:
        log.note(f"b-roll: {len(placed)} clips > budget {budget}, keeping keyword hits first")
        placed = sorted(placed, key=lambda x: (x["how"] != "keyword", x["start"]))[:budget]
        placed.sort(key=lambda x: x["start"])
    return placed

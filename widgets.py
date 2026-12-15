"""Widgets BEHIND the speaker: animated cards that show what is being said (number, checklist, bank account, credit
gauge, application stamp, document, growth chart, icon card).

Only when it makes sense. plan() reads the real transcript (never the script) and returns [] unless the speaker
says something a card can honestly show: no invented amounts or names; "you don't need ..." gets no card; personal /
faith stories, raw-selfie reels (T4), very tight framing and very short reels get none.
job.widgets = false (or edit.py --widgets off) switches them off for one video.

How a scene is made (OpenCV only): the person is cut out of every frame (MediaPipe selfie model, Apache-2.0), the room
behind is softened and darkened, the card is drawn on it, and the person goes back on top, moved down a little so
the card has space above the head. Each scene is a short frame-exact clip that render.py lays over the picture.
"""
from __future__ import annotations

import math
import re
import subprocess
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from common import EMOJI_DIR, FONTS_DIR, FPS, H, ROOT, W, Log, ffmpeg_exe
from cut import norm

MODEL = ROOT / "assets" / "models" / "selfie_segmentation.tflite"
HOOK_END, TAIL, HOLD, GAP = 3.5, 0.8, 3.4, 2.6
MAX_SHARE, MAX_SCENES = 0.42, 5
CARD_W, CARD_H = 900, 400
EMERALD_T, EMERALD_B, GOLD, GOLD_L = (25, 77, 51), (20, 61, 42), (198, 152, 58), (225, 203, 104)
CREAM, WHITE, PINK, INK = (250, 247, 238), (250, 253, 250), (234, 11, 135), (24, 46, 36)
RED, GREEN, GREY = (200, 48, 60), (34, 139, 84), (205, 208, 198)

PRIVATE = {"divorce", "divorced", "violence", "domestic", "abuse", "abused", "abusive", "survivor", "jesus", "god",
           "lord", "pray", "prayer", "praying", "faith", "funeral", "cancer", "grief", "narcissist", "depressed"}
NEG = {"no", "not", "never", "without", "dont", "doesnt", "didnt", "cant", "wont", "isnt", "arent", "missing",
       "lack", "stop", "aint", "wasnt"}
NO_NEED = re.compile(r"\b(dont|do not|doesnt|never|not) (even |really )?(need|have to|want)\b")

CHECK_ITEMS = [  # spoken phrase -> tile text
    ("operating agreement", "OPERATING AGREEMENT"), ("llc", "LLC"), ("ein", "EIN"),
    ("business bank account", "BUSINESS BANK ACCOUNT"), ("bank account", "BANK ACCOUNT"),
    ("business address", "BUSINESS ADDRESS"), ("business phone", "BUSINESS PHONE"), ("website", "WEBSITE"),
    ("duns number", "DUNS NUMBER"), ("business license", "BUSINESS LICENSE"), ("business plan", "BUSINESS PLAN"),
    ("tax returns", "TAX RETURNS"), ("trademark", "TRADEMARK"), ("bank statements", "BANK STATEMENTS"),
    ("registered agent", "REGISTERED AGENT"), ("bookkeeping", "BOOKKEEPING"),
]
DOCS = [("operating agreement", "OPERATING AGREEMENT"), ("partnership agreement", "PARTNERSHIP AGREEMENT"),
        ("business plan", "BUSINESS PLAN"), ("contract", "CONTRACT"), ("contracts", "CONTRACT"),
        ("trademark", "TRADEMARK"), ("articles of organization", "ARTICLES OF ORGANIZATION"), ("lease", "LEASE")]
ICONS = [  # phrase, title, small line, emoji, strong?
    ("new offer", "NEW OFFER", "LAUNCHING", "1f680", True), ("webinar", "WEBINAR", "LIVE", "1f4e2", True),
    ("webinars", "WEBINARS", "LIVE", "1f4e2", True), ("masterclass", "MASTERCLASS", "LIVE", "1f4e2", True),
    ("protect your", "PROTECT YOUR BUSINESS", "", "1f6e1", False), ("asset protection", "ASSET PROTECTION", "", "1f6e1", True),
    ("deadline", "DEADLINE", "", "23f0", True), ("business partner", "BUSINESS PARTNER", "", "1f91d", True),
    ("business taxes", "BUSINESS TAXES", "", "1f9fe", True), ("business funding", "BUSINESS FUNDING", "", "1f4b5", True),
    ("get funding", "BUSINESS FUNDING", "", "1f4b5", True), ("apply for funding", "BUSINESS FUNDING", "APPLY", "1f4b5", True),
    ("business loan", "BUSINESS LOAN", "", "1f4b5", True),
    ("grants", "GRANTS", "", "1f4b5", False),
]


# ------------------------------------------------------------------ what to show
def _find(toks, phrase, start=0):
    p = [norm(x) for x in phrase.split()]
    for i in range(start, len(toks) - len(p) + 1):
        if toks[i:i + len(p)] == p:
            yield i


def _stat(words, toks, i):
    """A number worth a card: money, %, "20+ years", "10 top applicants". Returns (prefix, value, suffix, label)."""
    raw = words[i]["w"].strip().strip(".,!?;:\"'")
    m = re.fullmatch(r"(\$?)(\d{1,3}(?:,\d{3})+|\d+)(\+|%|k|K|M)?\+?", raw)
    if not m:
        return None
    val = int(m[2].replace(",", ""))
    unit = m[3] or ("+" if raw.endswith("+") else "")
    if toks[i + 1:i + 2] == ["plus"]:            # "20 plus years"
        words, toks, unit = words[:i + 1] + words[i + 2:], toks[:i + 1] + toks[i + 2:], "+"
    nxt = [x for x in toks[i + 1:i + 4]]
    if not m[1] and not unit:
        if val < 5 or 1900 <= val <= 2100 or (nxt and nxt[0] in {"am", "pm", "oclock", "minutes", "seconds", "st", "th"}):
            return None
        if i and toks[i - 1] in {"number", "step", "tip", "point", "chapter", "part", "form", "at", "section"}:
            return None
    label, skip = [], {"a", "an", "the", "of", "in", "as", "for", "and", "to", "is", "that", "you", "i", "from", "with"}
    for k in range(i + 1, min(len(words), i + 5)):
        if words[k - 1]["w"].rstrip()[-1:] in ".?!,;" or words[k]["s"] - words[k - 1]["e"] > 0.8:
            break
        if toks[k] in skip:
            if label:
                break
            continue
        label.append(re.sub(r"[^\w'&-]", "", words[k]["w"]).upper())
        if len(label) == 3:
            break
    if toks[i + 1:i + 2] in (["dollars"], ["percent"]):
        label = label[1:]
        m1, unit = ("$", unit) if toks[i + 1] == "dollars" else ("", "%")
    else:
        m1 = m[1]
    if label[:1] == ["YEARS"] and "attorney" in toks[i + 2:i + 8]:
        label = ["YEARS", "AS AN", "ATTORNEY"]
    if not label:
        if not m1 and unit != "%":
            return None
        label = [""]
    return m1, val, unit.upper() if unit in "kK" else unit, " ".join(label)


def _candidates(words, toks):
    """[(start, score, kind, data, reason)] for everything in the speech that a card could show."""
    out = []
    near_neg = lambda i, n=3: any(t in NEG for t in toks[max(0, i - n):i])
    no_need = lambda i: bool(NO_NEED.search(" ".join(toks[max(0, i - 5):i])))
    # checklist: 2+ different items named close together
    hits, used = [], set()
    for phrase, title in CHECK_ITEMS:
        for i in _find(toks, phrase):
            span = set(range(i, i + len(phrase.split())))
            if span & used or no_need(i):
                continue
            used |= span
            hits.append((words[i]["s"], title, not near_neg(i, 2), i))
    hits.sort()
    k = 0
    while k < len(hits):
        grp, seen = [hits[k]], {hits[k][1]}
        for h in hits[k + 1:]:
            if h[0] - grp[-1][0] > 4.5 or h[0] - grp[0][0] > 8 or len(grp) == 4:
                break
            if h[1] not in seen:
                grp.append(h); seen.add(h[1])
        if len(grp) >= 2:
            out.append((grp[0][0], 9, "checklist", {"items": [(g[1], g[0], g[2]) for g in grp]}, "several items named"))
            k += len(grp)
        else:
            k += 1
    for i, t in enumerate(toks):
        s = words[i]["s"]
        st = _stat(words, toks, i)
        if st:
            out.append((s, 8 if st[0] or st[2] else 6, "stat", {"stat": st}, f"number: {words[i]['w']}"))
        if t in {"denied", "declined", "rejected"} and not near_neg(i, 4):
            out.append((s, 7, "decision", {"ok": False, "word": t.upper()}, t))
        if t == "approved" and not near_neg(i, 4):
            out.append((s, 7, "decision", {"ok": True, "word": "APPROVED"}, t))
        if t in {"grow", "growth", "growing", "scale", "scaling"} and not near_neg(i):
            title = {"grow": "GROWTH", "growing": "GROWTH", "scaling": "SCALE"}.get(t, t.upper())
            out.append((s, 4, "growth", {"title": title}, t))
    for ph in ("credit score", "business credit", "personal credit"):
        for i in _find(toks, ph):
            if not no_need(i):
                out.append((words[i]["s"], 6, "gauge", {"title": ph.upper()}, ph))
    for ph, title in (("business bank account", "BUSINESS BANK ACCOUNT"), ("business account", "BUSINESS BANK ACCOUNT"),
                      ("bank statement", "BANK STATEMENT"), ("bank statements", "BANK STATEMENTS")):
        for i in _find(toks, ph):
            if not no_need(i):
                out.append((words[i]["s"], 6, "bank", {"title": title}, ph))
    # business money vs personal money
    for i, t in enumerate(toks):
        win = toks[i:i + 9]
        if t in {"commingling", "comingling"} or (t in {"mixing", "mixed", "mix", "separate"}
                                                  and "business" in toks[max(0, i - 7):i + 9] and "personal" in toks[max(0, i - 7):i + 9]):
            bad = t != "separate" and not near_neg(i, 2)
            out.append((words[i]["s"], 7, "split", {"title": "KEEP IT SEPARATE", "bad": bad}, "business vs personal money"))
    for ph in ("same address", "consistent business address", "business address"):
        for i in _find(toks, ph):
            if not no_need(i) and not near_neg(i, 2):
                out.append((words[i]["s"], 6, "icon", {"title": "ONE BUSINESS ADDRESS", "small": "SAME EVERYWHERE",
                                                       "emoji": "1f3e2"}, ph))
    for ph, title in DOCS:
        for i in _find(toks, ph):
            if not no_need(i):
                out.append((words[i]["s"], 6, "document",
                            {"title": title, "missing": near_neg(i, 2)}, ph))
    for ph, title, small, emo, strong in ICONS:
        for i in _find(toks, ph):
            if not near_neg(i) and not no_need(i):
                out.append((words[i]["s"], 5 if strong else 2, "icon", {"title": title, "small": small, "emoji": emo}, ph))
    return out


def plan(job: dict, words: list[dict], out_duration: float, template: str, log: Log, busy=()) -> list[dict]:
    """-> [{"kind", "start", "end", "data", "why"}] on the output timeline; [] = this video needs no widgets."""
    if job.get("widgets") is False or str(job.get("widgets", "")).lower() in ("off", "no", "false"):
        log("widgets: switched off for this job"); return []
    if template.upper().startswith("T4") or out_duration < 9 or len(words) < 15:
        log("widgets: none (raw selfie style or very short reel)"); return []
    toks = [norm(w["w"]) for w in words]
    if sum(t in PRIVATE for t in toks) >= 2:
        log("widgets: none (personal / faith story)"); return []
    cands = [c for c in _candidates(words, toks) if HOOK_END - 0.3 <= c[0] <= out_duration - TAIL - 2.0]
    picked: list[dict] = []
    titles: set[str] = set()
    total = 0.0
    for s, score, kind, data, why in sorted(cands, key=lambda c: (-c[1], c[0])):
        hold = HOLD
        if kind == "checklist":
            hold = min(6.0, max(HOLD, data["items"][-1][1] - s + 1.8))
        a = max(HOOK_END, s - 0.2)
        b = min(out_duration - TAIL, a + hold)
        a, b = round(a * FPS) / FPS, round(b * FPS) / FPS
        title = kind if kind in ("split", "decision") else str(data.get("title") or data.get("word") or data.get("stat") or kind)
        if (b - a < 2.0 or title in titles or len(picked) >= MAX_SCENES or total + b - a > MAX_SHARE * out_duration
                or any(a < p["end"] + GAP and b + GAP > p["start"] for p in picked)
                or any(a < y and b > x for x, y in busy)):
            continue
        picked.append({"kind": kind, "start": a, "end": b, "data": data, "why": why, "score": score})
        titles.add(title); total += b - a
    if picked and max(p["score"] for p in picked) < 5 and len(picked) < 2:
        log("widgets: none (only one weak hint in the speech)"); return []
    return sorted(picked, key=lambda p: p["start"])


# ------------------------------------------------------------------ drawing (2x size, then scaled down)
SS = 2


@lru_cache(maxsize=64)
def _font(name: str, size: int):
    files = {"bk": "Montserrat-Black.ttf", "xb": "Montserrat-ExtraBold.ttf", "sb": "Montserrat-SemiBold.ttf",
             "it": "PlayfairDisplay-Italic.ttf"}
    return ImageFont.truetype(str(FONTS_DIR / files[name]), size * SS)


def _fit(name, text, size, maxw):
    while size > 20 and _font(name, size).getlength(text) > maxw * SS:
        size -= 2
    return size


def ease(t, d=0.35):
    t = min(1.0, max(0.0, t / d))
    return 1 - (1 - t) ** 3


def pop(t, d=0.32):
    """0 -> 1 with a small overshoot."""
    t = min(1.0, max(0.0, t / d))
    return 1 + 2.2 * (t - 1) ** 3 + 1.2 * (t - 1) ** 2


class Pen:
    def __init__(self, im):
        self.im, self.d = im, ImageDraw.Draw(im)

    def text(self, x, y, s, font, size, fill, anchor="mm"):
        self.d.text((x * SS, y * SS), s, font=_font(font, int(size)), fill=fill, anchor=anchor)

    def rr(self, x, y, w, h, r, fill=None, outline=None, width=0):
        if w > 1 and h > 1:
            self.d.rounded_rectangle([x * SS, y * SS, (x + w) * SS, (y + h) * SS], r * SS, fill, outline, int(width * SS))

    def line(self, pts, fill, width):
        self.d.line([(x * SS, y * SS) for x, y in pts], fill=fill, width=int(width * SS), joint="curve")

    def dot(self, x, y, r, fill):
        self.d.ellipse([(x - r) * SS, (y - r) * SS, (x + r) * SS, (y + r) * SS], fill=fill)

    def tick(self, x, y, r, t, ok=True):
        """Round check / cross that draws itself."""
        p = pop(t)
        if p <= 0:
            return
        self.dot(x, y, r * p, GREEN if ok else RED)
        k, g = r * 0.5, ease(t - 0.12, 0.2)
        if g <= 0:
            return
        if ok:
            a, b, c = (x - k, y + k * 0.1), (x - k * 0.2, y + k * 0.8), (x + k, y - k * 0.7)
            self.line([a, (a[0] + (b[0] - a[0]) * min(1, g * 2), a[1] + (b[1] - a[1]) * min(1, g * 2))], WHITE, r * 0.22)
            if g > 0.5:
                q = (g - 0.5) * 2
                self.line([b, (b[0] + (c[0] - b[0]) * q, b[1] + (c[1] - b[1]) * q)], WHITE, r * 0.22)
        else:
            self.line([(x - k * .8, y - k * .8), (x - k * .8 + 1.6 * k * g, y - k * .8 + 1.6 * k * g)], WHITE, r * 0.22)
            self.line([(x + k * .8, y - k * .8), (x + k * .8 - 1.6 * k * g, y - k * .8 + 1.6 * k * g)], WHITE, r * 0.22)

    def emoji(self, stem, x, y, size):
        p = EMOJI_DIR / f"{stem}.png"
        if p.exists() and size > 4:
            e = Image.open(p).convert("RGBA").resize((int(size * SS),) * 2, Image.LANCZOS)
            self.im.alpha_composite(e, (int((x - size / 2) * SS), int((y - size / 2) * SS)))


@lru_cache(maxsize=4)
def _emerald(w, h):
    im = Image.new("RGBA", (w * SS, h * SS))
    g = np.linspace(0, 1, h * SS)[:, None, None]
    a = (np.array(EMERALD_T) * (1 - g) + np.array(EMERALD_B) * g).repeat(w * SS, 1)
    im = Image.fromarray(np.dstack([a, np.full(a.shape[:2], 255)]).astype(np.uint8), "RGBA")
    m = Image.new("L", im.size)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, w * SS - 1, h * SS - 1], 26 * SS, 255)
    im.putalpha(m)
    ImageDraw.Draw(im).rounded_rectangle([2, 2, w * SS - 3, h * SS - 3], 26 * SS, None, GOLD, 3 * SS)
    return im


def _header(p: Pen, title, w):
    p.text(w / 2, 50, title, "xb", _fit("xb", title, 38, w - 90), GOLD_L)
    p.line([(w / 2 - 70, 84), (w / 2 + 70, 84)], GOLD, 3)


def draw(kind: str, data: dict, t: float, start: float, w=CARD_W, h=CARD_H) -> Image.Image:
    """Card at t seconds after the scene start. The lower ~60 px may be hidden by the head: keep them free."""
    im = _emerald(w, h).copy()
    p = Pen(im)
    if kind == "stat":
        pre, val, unit, label = data["stat"]
        n = int(round(val * ease(t - 0.15, 0.9)))
        full, txt = f"{pre}{val:,}{unit}", f"{pre}{n:,}{unit}"
        size = _fit("bk", full, 190, w - 120)
        p.text(w / 2, 138 if label else 175, txt, "bk", size, GOLD_L)
        if label and t > 0.35:
            q = ease(t - 0.35)
            p.text(w / 2, 272 + (1 - q) * 14, label, "xb", _fit("xb", label, 60, w - 110), WHITE + (int(255 * q),))
    elif kind == "checklist":
        items = data["items"]
        two = len(items) > 2
        cw, ch = ((w - 90) / 2, 124) if two else (w - 120, 124)
        for k, (title, at, ok) in enumerate(items):
            tt = t - (0.2 if k == 0 else max(0.35, at - start))
            q = ease(tt, 0.28)
            if q <= 0:
                continue
            x = 30 + (k % 2) * (cw + 30) if two else 60
            y = (36 + (k // 2) * (ch + 22) if two else 40 + k * (ch + 22)) + (1 - q) * 24
            p.rr(x, y, cw, ch, 18, (38, 46, 35), GOLD if ok else RED, 2.5)
            p.tick(x + 58, y + ch / 2, 30, tt - 0.1, ok)
            lines = [title]
            if _font("xb", 36).getlength(title) > (cw - 130) * SS and " " in title:
                ws = title.split(); c = min(range(1, len(ws)), key=lambda c: abs(len(" ".join(ws[:c])) - len(" ".join(ws[c:]))))
                lines = [" ".join(ws[:c]), " ".join(ws[c:])]
            sz = min(_fit("xb", l, 38, cw - 130) for l in lines)
            for j, l in enumerate(lines):
                p.text(x + 106, y + ch / 2 + (j - (len(lines) - 1) / 2) * sz * 1.15, l, "xb", sz, WHITE, "lm")
    elif kind == "bank":
        p.rr(26, 22, w - 52, h - 44, 18, CREAM)
        p.rr(26, 22, w - 52, 82, 18, EMERALD_T); p.d.rectangle([26 * SS, 70 * SS, (w - 26) * SS, 104 * SS], fill=EMERALD_T)
        p.emoji("1f3e6", 78, 63, 56)
        p.text(122, 63, data["title"], "xb", _fit("xb", data["title"], 38, w - 200), WHITE, "lm")
        for k in range(3):
            q = ease(t - 0.25 - 0.22 * k, 0.3)
            if q > 0:
                y = 142 + k * 66
                p.rr(60, y, (300 - k * 44) * q, 22, 11, (196, 204, 192))
                p.rr(60, y + 30, 150 * q, 12, 6, (222, 224, 214))
                p.rr(w - 250, y + 4, 120 * q, 24, 12, (158, 190, 168))
                p.tick(w - 86, y + 16, 22, t - 0.55 - 0.22 * k)
    elif kind == "split":
        tw, gap = 380, 60
        for k, (name, emo, col) in enumerate((("BUSINESS", "1f3e2", GOLD), ("PERSONAL", "1f3e0", PINK))):
            q = ease(t - 0.1 - 0.15 * k, 0.35)
            if q <= 0:
                continue
            x = (w - 2 * tw - gap) / 2 + k * (tw + gap) + (1 - q) * (-60 if k == 0 else 60)
            p.rr(x, 40, tw, 180, 20, (38, 46, 35), col, 3)
            p.emoji(emo, x + tw / 2, 102, 92)
            p.text(x + tw / 2, 184, name, "xb", 42, WHITE)
        p.line([(w / 2, 48), (w / 2, 48 + 164 * ease(t - 0.4, 0.4))], GOLD_L, 5)
        q = ease(t - 0.6)
        if q > 0:
            p.text(w / 2 + 34, 284, "DON'T MIX THE MONEY" if data["bad"] else data["title"], "xb", 46, GOLD_L + (int(255 * q),))
            p.tick(w / 2 - (330 if data["bad"] else 265), 284, 28, t - 0.7, not data["bad"])
    elif kind == "gauge":
        _header(p, data["title"], w)
        cx, cy, r = w / 2, 318, 190
        for a0, a1, col in ((180, 238, RED), (241, 299, (232, 178, 58)), (302, 360, GREEN)):
            p.d.arc([(cx - r) * SS, (cy - r) * SS, (cx + r) * SS, (cy + r) * SS], a0, a1, fill=col, width=40 * SS)
        q = ease(t - 0.2, 1.1)
        a = math.radians(188 + 140 * q + 2.5 * math.sin(t * 7) * (1 - q))
        p.line([(cx, cy), (cx + math.cos(a) * 138, cy + math.sin(a) * 138)], WHITE, 10)
        p.dot(cx, cy, 18, GOLD_L)
    elif kind == "decision":
        p.rr(26, 22, w - 52, h - 44, 18, CREAM)
        p.text(60, 66, "FUNDING APPLICATION", "xb", 36, INK, "lm")
        for k, ww in enumerate((520, 620, 430)):
            q = ease(t - 0.1 - 0.1 * k, 0.3)
            p.rr(60, 112 + k * 56, ww * q, 22, 11, (212, 214, 204))
        tt = t - 0.35
        if tt > 0:
            col = GREEN if data["ok"] else PINK
            st = Image.new("RGBA", (640 * SS, 190 * SS)); sp = Pen(st)
            sp.rr(6, 6, 628, 178, 20, (255, 255, 255, 235), col, 12)
            sp.text(320, 93, data["word"], "bk", _fit("bk", data["word"], 100, 560), col)
            k = 1 + 0.6 * (1 - ease(tt, 0.14))
            st = st.resize((int(st.width * k), int(st.height * k)), Image.LANCZOS).rotate(8, Image.BICUBIC, expand=True)
            x, y = w * SS // 2 - st.width // 2, 178 * SS - st.height // 2
            im.alpha_composite(st.crop((max(0, -x), max(0, -y), st.width, st.height)), (max(0, x), max(0, y)))
    elif kind == "document":
        pw, x0 = 640, (w - 640) / 2
        p.rr(x0, 20, pw, h - 40, 12, CREAM)
        p.text(w / 2, 66, data["title"], "xb", _fit("xb", data["title"], 40, pw - 70), INK)
        p.line([(x0 + 60, 98), (x0 + pw - 60, 98)], GOLD, 3)
        for k, ww in enumerate((520, 490, 360)):
            p.rr(x0 + 60, 126 + k * 38, ww * ease(t - 0.15 - 0.12 * k, 0.35), 15, 7, GREY)
        if data.get("missing"):
            p.tick(x0 + pw - 70, 268, 46, t - 0.6, False)
            p.text(x0 + 60, 268, "MISSING", "bk", 44, RED + (int(255 * ease(t - 0.6)),), "lm")
        else:
            q = ease(t - 0.7, 0.8)
            pts = [(x0 + 70 + u * 250, 262 + 20 * math.sin(u * 17) * (1 - u * 0.55)) for u in np.linspace(0, max(0.02, q), 50)]
            if q > 0:
                p.line(pts, (30, 60, 140), 5)
            p.line([(x0 + 60, 292), (x0 + 350, 292)], (150, 150, 140), 2)
            p.tick(x0 + pw - 90, 258, 40, t - 1.3)
    elif kind == "growth":
        _header(p, data["title"], w)
        pts = [(90, 300), (235, 268), (370, 282), (520, 218), (660, 176), (810, 112)]
        for y in (140, 195, 250, 305):
            p.line([(70, y), (w - 70, y)], (52, 98, 72), 2)
        q = ease(t - 0.2, 1.2) * (len(pts) - 1)
        shown = pts[:int(q) + 1]
        if int(q) < len(pts) - 1:
            (ax, ay), (bx, by), f = pts[int(q)], pts[int(q) + 1], q - int(q)
            shown = shown + [(ax + (bx - ax) * f, ay + (by - ay) * f)]
        if len(shown) > 1:
            fill = Image.new("RGBA", im.size)
            ImageDraw.Draw(fill).polygon([(x * SS, y * SS) for x, y in shown + [(shown[-1][0], 312), (shown[0][0], 312)]],
                                         fill=GOLD + (70,))
            im.alpha_composite(fill)
            p.line(shown, GOLD_L, 10)
        p.dot(*shown[-1], 16, WHITE); p.dot(*shown[-1], 10, PINK)
    else:  # icon card
        q = ease(t - 0.2)
        ws = data["title"].split()
        lines = [data["title"]] if len(ws) < 2 else [" ".join(ws[:(len(ws) + 1) // 2]), " ".join(ws[(len(ws) + 1) // 2:])]
        sz = min(_fit("bk", l, 92, w - 360) for l in lines)
        # icon + text centred together
        tw = max([_font("bk", sz).getlength(l) / SS for l in lines]
                 + [_font("xb", 34).getlength(data["small"]) / SS + 40 if data["small"] else 0])
        x0 = max(40, (w - 190 - 40 - tw) / 2)
        p.emoji(data["emoji"], x0 + 95, 165, 190 * pop(t - 0.05, 0.4))
        tx = x0 + 230
        y0 = 165 - (len(lines) - 1) * sz * 0.54 + (26 if data["small"] else 0)
        if data["small"]:
            p.dot(tx + 14, 62, 11 + 2 * math.sin(t * 6), PINK)
            p.text(tx + 38, 62, data["small"], "xb", 34, GOLD_L, "lm")
        for k, l in enumerate(lines):
            p.text(tx + (1 - q) * 30, y0 + k * sz * 1.08, l, "bk", sz, WHITE + (int(255 * q),), "lm")
    return im.resize((w, h), Image.LANCZOS)


# ------------------------------------------------------------------ cutting out the person
class Matte:
    """Soft person mask per frame: model -> largest body -> edges follow the picture -> steady over time."""

    def __init__(self):
        import cv2
        self.cv = cv2
        self.net = cv2.dnn.readNetFromTFLite(str(MODEL))
        self.prev = None

    def __call__(self, frame, reset=False):
        cv = self.cv
        sw, sh = 432, 768
        small = cv.resize(frame, (sw, sh), interpolation=cv.INTER_AREA)
        self.net.setInput(cv.dnn.blobFromImage(small, 1 / 255.0, (256, 256), swapRB=True))
        m = cv.resize(self.net.forward().reshape(256, 256), (sw, sh), interpolation=cv.INTER_LINEAR)
        hard = (m > 0.35).astype(np.uint8)
        hard = cv.morphologyEx(hard, cv.MORPH_CLOSE, cv.getStructuringElement(cv.MORPH_ELLIPSE, (25, 25)))
        # fill holes (headphones, glasses, gaps): everything not connected to the outside is person
        n, lab, st, _ = cv.connectedComponentsWithStats(hard, connectivity=8)
        if n > 1:
            big = 1 + int(np.argmax(st[1:, cv.CC_STAT_AREA]))
            hard = (lab == big).astype(np.uint8)
        n, lab, st, _ = cv.connectedComponentsWithStats(1 - hard, connectivity=4)
        for k in range(1, n):
            if st[k, cv.CC_STAT_AREA] < 0.012 * sw * sh:
                hard[lab == k] = 1
        sure = cv.erode(hard, np.ones((9, 9), np.uint8))
        m = np.maximum(np.where(hard > 0, np.maximum(m, 0.0), np.minimum(m, 0.25)), sure).astype(np.float32)
        # guided filter: snap the soft edge onto the real edge in the picture
        g = cv.cvtColor(small, cv.COLOR_BGR2GRAY).astype(np.float32) / 255
        r, eps = (17, 17), 4e-4
        box = lambda a: cv.boxFilter(a, -1, r)
        mg, mm = box(g), box(m)
        a = (box(g * m) - mg * mm) / (box(g * g) - mg * mg + eps)
        m = np.clip(box(a) * g + box(mm - a * mg), 0, 1)
        if self.prev is not None and not reset:
            m = 0.7 * m + 0.3 * self.prev
        self.prev = m
        m = np.clip((m - 0.30) / 0.50, 0, 1)
        return cv.resize(m, (frame.shape[1], frame.shape[0]), interpolation=cv.INTER_CUBIC).clip(0, 1)


def _shadow(w, h):
    m = Image.new("L", (w + 120, h + 120))
    ImageDraw.Draw(m).rounded_rectangle([60, 60, w + 60, h + 60], 26, 150)
    return np.asarray(m.filter(ImageFilter.GaussianBlur(22)), np.float32) / 255


def make_scenes(src, info, plan_: dict, framing: dict, scenes: list[dict], face: dict | None, template: str,
                workdir: Path, log: Log) -> list[dict]:
    """Renders each planned scene to workdir/widgetN.mp4. Scenes without enough room are skipped with a note."""
    import cv2

    import render
    done = []
    matte = Matte()
    cuts = [round(s["start"] * FPS) for s in plan_["shots"]]
    top = 190
    shadow = _shadow(CARD_W, CARD_H)
    for n, sc in enumerate(scenes):
        g, last = render.picture_graph(info, plan_, framing, window=(sc["start"], sc["end"]))
        g.append(f"[{last}]scale=out_color_matrix=bt709:out_range=pc,format=bgr24[o]")
        raw = workdir / f"widget{n}.bgr"
        cmd = [ffmpeg_exe(), "-hide_banner", "-nostdin", "-y", "-loglevel", "error", "-i", str(src), "-filter_complex",
               ";".join(g), "-map", "[o]", "-an", "-fps_mode", "passthrough", "-f", "rawvideo", str(raw)]
        r = subprocess.run(cmd, capture_output=True, text=True)
        size = W * H * 3
        cnt = raw.stat().st_size // size if raw.exists() else 0
        want = round((sc["end"] - sc["start"]) * FPS)
        if r.returncode or cnt < want - 1:
            log.note(f"widgets: {sc['kind']} skipped (frames {cnt}/{want} {r.stderr[-200:]})")
            raw.unlink(missing_ok=True)
            continue
        fr = np.memmap(raw, np.uint8, "r", shape=(cnt, H, W, 3))
        # room check on a few frames: where is the top of the head, is the person found at all?
        tops, areas = [], []
        for k in range(0, cnt, max(1, cnt // 8)):
            m = matte(np.asarray(fr[k]), reset=True) > 0.5
            rows = np.flatnonzero(m[:, 200:880].sum(1) > 60)
            tops.append(int(rows[0]) if len(rows) else 0); areas.append(float(m.mean()))
        head, area = float(np.percentile(tops, 20)), float(np.median(areas))
        chin = (face or {}).get("chin") or 1000
        dy = float(np.clip(top + CARD_H - 62 - head, 0, max(0, min(540, 1390 - chin))))
        visible = head + dy - top
        why = None
        if not 0.15 < area < 0.86:
            why = f"person not clearly found (area {area:.2f})"
        elif float(np.median(tops)) < 8:
            why = "head is cut off at the top of the picture"
        elif visible < CARD_H * 0.72:
            why = f"face too close to the camera ({visible:.0f} px free)"
        if why:
            log.note(f"widgets: {sc['kind']} at {sc['start']:.1f}s skipped, {why}")
            del fr; raw.unlink(missing_ok=True)
            continue
        dy = int(round(dy))
        out = workdir / f"widget{n}.mp4"
        enc = subprocess.Popen([ffmpeg_exe(), "-hide_banner", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
                                "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-vf",
                                "scale=in_range=pc:out_range=tv:out_color_matrix=bt709,format=yuv420p", "-c:v", "libx264",
                                "-preset", "veryfast", "-crf", "12", "-colorspace", "bt709", "-color_range", "tv", str(out)],
                               stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        dur, first = cnt / FPS, round(sc["start"] * FPS)
        matte.prev = None
        x0 = (W - CARD_W) // 2
        for k in range(cnt):
            f = np.asarray(fr[k])
            t = k / FPS
            e = min(ease(t, 0.4), ease(dur - 1 / FPS - t, 0.35))        # 0 = untouched picture, 1 = full scene
            if e <= 0.001:
                enc.stdin.write(f.tobytes()); continue
            m = matte(f, reset=(first + k) in cuts)
            # the room without the person: blur that ignores the person's pixels, darker, a touch of emerald
            s = cv2.resize(f, (108, 192), interpolation=cv2.INTER_AREA).astype(np.float32)
            ms = 1 - cv2.dilate(cv2.resize(m, (108, 192), interpolation=cv2.INTER_AREA), np.ones((5, 5)))
            num = cv2.GaussianBlur(s * ms[..., None], (0, 0), 5); den = cv2.GaussianBlur(ms, (0, 0), 5)
            num2 = cv2.GaussianBlur(s * ms[..., None], (0, 0), 30); den2 = cv2.GaussianBlur(ms, (0, 0), 30)
            q = np.clip(den / 0.25, 0, 1)[..., None]
            room = q * num / (den[..., None] + 1e-3) + (1 - q) * num2 / (den2[..., None] + 1e-3)
            room = cv2.GaussianBlur(room, (0, 0), 2) * 0.52 + np.array([22, 30, 12], np.float32) * 0.35
            bg = cv2.resize(room, (W, H), interpolation=cv2.INTER_CUBIC)
            ff = f.astype(np.float32)
            bg = ff + (bg - ff) * min(1.0, e * 1.6)
            # card: slides up from behind the head
            card = np.asarray(draw(sc["kind"], sc["data"], t, sc["start"]), np.float32)
            y = int(top + (1 - e) * 150)
            al = card[..., 3:] / 255 * min(1.0, e * 1.3)
            ya, yb, xa, xb = y - 48, y + CARD_H + 72, max(0, x0 - 60), min(W, x0 + CARD_W + 60)
            bg[ya:yb, xa:xb] *= 1 - 0.75 * e * shadow[:yb - ya, xa - (x0 - 60):xa - (x0 - 60) + xb - xa, None]
            reg = bg[y:y + CARD_H, x0:x0 + CARD_W]
            reg += (card[..., 2::-1] - reg) * al
            # the person back on top, moved down
            d = int(round(dy * e))
            if d:
                mm = np.zeros_like(m); mm[d:] = m[:-d]
                r = min(40, d)                       # no hard edge where the old top of the picture is now
                mm[d:d + r] *= np.clip((np.arange(r) - 10) / max(1, r - 10), 0, 1)[:, None] ** 2
                pp = np.empty_like(ff); pp[d:] = ff[:-d]; pp[:d] = ff[:1]
            else:
                mm, pp = m, ff
            res = bg + (pp - bg) * mm[..., None]
            enc.stdin.write(np.clip(res + 0.5, 0, 255).astype(np.uint8).tobytes())
        enc.stdin.close()
        err = enc.stderr.read().decode()[-300:]
        del fr
        raw.unlink(missing_ok=True)
        if enc.wait():
            log.note(f"widgets: {sc['kind']} skipped (encode: {err})")
            continue
        done.append({**sc, "path": str(out), "scene": True, "dy": dy})
        log(f"widget {sc['kind']} {sc['start']:.1f}-{sc['end']:.1f}s ({sc['why']}), speaker moved {dy}px")
    return done

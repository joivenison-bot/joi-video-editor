"""All on-screen graphics for Joi's reels (style guide 14-EDITING.md section 10).

Builds ONE .ass subtitle file (libass draws text + vector boxes) and a list of emoji PNG overlays
(libass cannot draw colour emoji). Coordinates are in the 1080x1920 canvas.

Elements:
  hook box 0-3.3 s (Style A black/serif, B white pill, C mint)   + emoji at the end of the hook text
  T1 captions: 2-3 words, Montserrat ExtraBold 78 px caps, karaoke active word gold/pink, pop 90->100 % 80 ms
  T2a captions: 2 lines x 2-4 words, Montserrat Black 64 px, one keyword yellow on a purple box
  T1 section chips "01/02/03" at y=190 when each script beat starts (+ progress dots)
  T1 list slate ("3 THINGS 01 02 03") just before the first point
  pink stamp on punch words (DENIED / UNBANKABLE / NEVER ...), -8 deg, 140 -> 100 % in 120 ms
  emoji pops (money -> money bag, bank -> bank, ...) above the spoken word for ~0.8 s
  optional T1 counter ("YOUR BUSINESS MAKES $66,000+ -> $100,000+") when job.counter is given
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from PIL import ImageFont

from common import EMOJI_DIR, FONTS_DIR
from cut import norm

# key: (file, libass family/full name, ASS-size / em-size ratio measured with libass)
FONTS = {
    "mont_xb": ("Montserrat-ExtraBold.ttf", "Montserrat ExtraBold", 1.5757),
    "mont_bk": ("Montserrat-Black.ttf", "Montserrat Black", 1.5710),
    "mont_sb": ("Montserrat-SemiBold.ttf", "Montserrat SemiBold", 1.5816),
    "serif": ("SourceSerif4-Regular.ttf", "Source Serif 4", 1.3642),
    "serif_b": ("SourceSerif4-Bold.ttf", "Source Serif 4 Bold", 1.3649),
    "inter": ("Inter-Medium.ttf", "Inter Medium", 1.2288),
    "playfair_i": ("PlayfairDisplay-Italic.ttf", "Playfair Display Italic", 1.4041),
}

# brand colours (style guide)
WHITE_CAP = "#F8FCFE"
GOLD = "#E1CB68"
PINK = "#D9137E"
CARD_GOLD = "#C6983A"
CARD_FILL = "#174631"      # midpoint of #194D33 -> #143D2A
CHIP_FILL = "#0C261A"
DOT_PINK = "#CD1C75"
DOT_GREY = "#8A8F8A"
STAMP = "#EA0B87"
T2_PURPLE = "#943CD2"
T2_YELLOW = "#FCEE00"

NUMBER_WORDS = {"one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
                "twenty", "thirty", "fifty", "hundred", "thousand", "million", "billion", "first", "second",
                "third", "double", "half"}
NEGATIVE = {"no", "not", "never", "dont", "cant", "wont", "didnt", "isnt", "arent", "denied", "stop", "without",
            "nothing", "none", "broke", "debt", "unbankable", "mistake", "mistakes", "wrong", "lose", "lost",
            "fail", "failed", "rejected", "declined", "risk", "risky", "illegal", "nobody", "zero"}
EMPHASIS = {"bankable", "funding", "capital", "credit", "money", "free", "llc", "ein", "bank", "approved",
            "protect", "protected", "legally", "own", "ownership", "wealth", "profit", "revenue", "key"}
STOP = {"the", "a", "an", "and", "or", "but", "to", "of", "in", "on", "for", "is", "are", "was", "it", "that",
        "this", "you", "your", "i", "we", "my", "me", "be", "so", "if", "at", "as", "with", "do", "have", "has",
        "just", "they", "them", "can", "will", "get", "got", "what", "when", "how", "from", "up", "out", "about",
        "its", "im", "youre", "dont", "going", "gonna", "like", "really", "because", "there", "their"}
PUNCH = {"denied", "unbankable", "never", "rejected", "declined", "broke"}

# keyword -> twemoji file stem (assets/emoji/<stem>.png)
EMOJI_MAP = [
    ({"money", "cash", "dollars", "dollar", "profit", "revenue", "income", "paid", "rich", "wealth"}, "1f4b0"),
    ({"bank", "banks", "banking", "bankable", "banker", "lender", "lenders"}, "1f3e6"),
    ({"llc", "llcs", "business", "businesses", "company", "companies", "corporation", "corp", "ein", "office"},
     "1f3e2"),
    ({"credit", "card", "cards"}, "1f4b3"),
    ({"check", "checklist", "yes", "approved", "approval", "correct"}, "2705"),
    ({"community", "together", "partner", "partners", "partnership", "team"}, "1f91d"),
    ({"no", "stop", "denied", "declined", "rejected", "denial"}, "1f6ab"),
    ({"warning", "careful", "mistake", "mistakes", "risk", "risky", "danger", "dangerous", "red", "flag"}, "26a0"),
    ({"grow", "growth", "growing", "scale", "scaling", "increase", "boost"}, "1f4c8"),
    ({"contract", "contracts", "document", "documents", "paperwork", "agreement", "agreements", "paper"}, "1f4c4"),
    ({"law", "laws", "legal", "legally", "attorney", "lawyer", "court", "judge", "lawsuit", "sue"}, "2696"),
    ({"funding", "fund", "funded", "capital", "loan", "loans", "grant", "grants", "financing"}, "1f4b5"),
    ({"tax", "taxes", "irs"}, "1f9fe"),
    ({"house", "home", "address", "residential", "property"}, "1f3e0"),
    ({"debt", "broke", "losing", "lose", "lost"}, "1f4c9"),
    ({"spend", "spending", "expensive", "fees", "cost"}, "1f4b8"),
    ({"goal", "goals", "target"}, "1f3af"),
    ({"protect", "protection", "protected", "asset", "assets", "shield"}, "1f6e1"),
    ({"idea", "tip", "tips", "secret", "secrets", "strategy"}, "1f4a1"),
    ({"launch", "launching"}, "1f680"),
    ({"deadline", "deadlines", "urgent"}, "23f0"),
    ({"key", "keys", "unlock"}, "1f511"),
    ({"fire", "hot", "lit"}, "1f525"),
    ({"queen", "boss", "ceo"}, "1f451"),
    ({"win", "winning", "won"}, "1f3c6"),
    ({"free"}, "1f911"),
]


# ------------------------------------------------------------------ basic helpers
@lru_cache(maxsize=64)
def _pil(key: str, em: int):
    return ImageFont.truetype(str(FONTS_DIR / FONTS[key][0]), em)


def tw(key: str, em: float, text: str) -> float:
    """Text width in px at `em` px (CSS-style font size)."""
    return _pil(key, int(round(em))).getlength(text) * (em / int(round(em)))


def fs(key: str, em: float) -> float:
    """ASS \\fs value for an em size."""
    return round(em * FONTS[key][2], 1)


def font_tags(key: str, em: float) -> str:
    return f"\\fn{FONTS[key][1]}\\fs{fs(key, em)}"


def c1(hexc: str) -> str:
    """ASS primary colour override from #RRGGBB (ASS uses BGR)."""
    return f"\\c&H{hexc[5:7]}{hexc[3:5]}{hexc[1:3]}&".upper().replace("\\C", "\\c")


def ts(t: float) -> str:
    t = max(0.0, t)
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def esc(s: str) -> str:
    return s.replace("\\", "").replace("{", "(").replace("}", ")")


def rrect(w: float, h: float, r: float) -> str:
    """ASS drawing of a rounded rectangle with top-left at (0,0)."""
    r = max(0.0, min(r, w / 2, h / 2))
    k = 0.5523 * r
    f = lambda v: f"{v:.1f}".rstrip("0").rstrip(".")
    if r == 0:
        return f"m 0 0 l {f(w)} 0 {f(w)} {f(h)} 0 {f(h)}"
    p = [f"m {f(r)} 0", f"l {f(w - r)} 0", f"b {f(w - r + k)} 0 {f(w)} {f(r - k)} {f(w)} {f(r)}",
         f"l {f(w)} {f(h - r)}", f"b {f(w)} {f(h - r + k)} {f(w - r + k)} {f(h)} {f(w - r)} {f(h)}",
         f"l {f(r)} {f(h)}", f"b {f(r - k)} {f(h)} 0 {f(h - r + k)} 0 {f(h - r)}",
         f"l 0 {f(r)}", f"b 0 {f(r - k)} {f(r - k)} 0 {f(r)} 0"]
    return " ".join(p)


class Ass:
    def __init__(self):
        self.events: list[tuple[int, float, float, str]] = []

    def add(self, layer: int, start: float, end: float, text: str):
        if end - start > 0.005:
            self.events.append((layer, start, end, text))

    def box(self, layer, start, end, x, y, w, h, r, fill, border=None, bw=2, extra=""):
        """Rounded box, top-left (x,y)."""
        bt = f"\\bord{bw}\\3c&H{border[5:7]}{border[3:5]}{border[1:3]}&" if border else "\\bord0"
        self.add(layer, start, end,
                 f"{{\\an7\\pos({x:.1f},{y:.1f})\\shad0{bt}{c1(fill)}{extra}\\p1}}{rrect(w, h, r)}{{\\p0}}")

    def text(self, layer, start, end, x, y, s, key, em, color, extra="", an=5):
        self.add(layer, start, end,
                 f"{{\\an{an}\\pos({x:.1f},{y:.1f}){font_tags(key, em)}\\bord0\\shad0{c1(color)}{extra}}}{esc(s)}")

    def render(self) -> str:
        head = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 2\n"
                "ScaledBorderAndShadow: yes\nYCbCr Matrix: None\n\n[V4+ Styles]\n"
                "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
                "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
                "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
                "Style: D,Montserrat ExtraBold,100,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,"
                "0,0,1,0,0,5,0,0,0,1\n\n[Events]\n"
                "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
        lines = [f"Dialogue: {l},{ts(s)},{ts(e)},D,,0,0,0,,{t}" for l, s, e, t in
                 sorted(self.events, key=lambda x: (x[1], x[0]))]
        return head + "\n".join(lines) + "\n"


# ------------------------------------------------------------------ emoji parsing
def _is_emoji_cp(cp: int) -> bool:
    return (cp >= 0x1F000 or 0x2600 <= cp <= 0x27BF or 0x2B00 <= cp <= 0x2BFF or 0x2934 <= cp <= 0x2935
            or cp in (0x203C, 0x2049, 0x2122, 0x2139, 0x3030, 0x303D, 0x3297, 0x3299, 0x00A9, 0x00AE)
            or 0x2190 <= cp <= 0x21FF or 0x231A <= cp <= 0x23FF or 0x25AA <= cp <= 0x25FE)


def split_emoji(text: str):
    """-> list of ("t", text) / ("e", stem) items."""
    out, buf, i, n = [], "", 0, len(text)
    while i < n:
        ch, cp = text[i], ord(text[i])
        nxt = ord(text[i + 1]) if i + 1 < n else 0
        if ch in "0123456789#*" and nxt in (0xFE0F, 0x20E3):  # keycap
            j = i + 1
            cps = [cp]
            while j < n and ord(text[j]) in (0xFE0F, 0x20E3):
                if ord(text[j]) == 0x20E3:
                    cps.append(0x20E3)
                j += 1
            if 0x20E3 in cps:
                if buf:
                    out.append(("t", buf)); buf = ""
                out.append(("e", "-".join(f"{c:x}" for c in cps)))
                i = j
                continue
        if _is_emoji_cp(cp) and not (0x1F3FB <= cp <= 0x1F3FF):
            cps, j = [cp], i + 1
            while j < n:
                c = ord(text[j])
                if c == 0xFE0F:
                    j += 1
                elif 0x1F3FB <= c <= 0x1F3FF:
                    cps.append(c); j += 1
                elif c == 0x200D and j + 1 < n:
                    cps += [0x200D, ord(text[j + 1])]; j += 2
                else:
                    break
            if buf:
                out.append(("t", buf)); buf = ""
            out.append(("e", "-".join(f"{c:x}" for c in cps)))
            i = j
            continue
        if cp in (0xFE0F, 0x200D) or 0x1F3FB <= cp <= 0x1F3FF:
            i += 1
            continue
        buf += ch
        i += 1
    if buf:
        out.append(("t", buf))
    return out


def emoji_png(stem: str) -> Path | None:
    for s in (stem, stem.split("-")[0]):
        p = EMOJI_DIR / f"{s}.png"
        if p.exists():
            return p
    return None


# ------------------------------------------------------------------ hook box
HOOK_STYLES = {
    #     font,     em, text,      box,       radius, pad, maxw, cy,  line-height
    "A": ("serif", 58, "#FFFFFF", "#000000", 0, 28, 760, 1240, 1.15),
    "B": ("mont_xb", 50, "#111111", "#FFFFFF", 14, 24, 800, 1160, 1.18),
    "C": ("serif", 66, "#12502E", "#CBFEE2", 10, 28, 820, 1060, 1.12),
}


def hook_style_for(template: str, job: dict) -> str:
    s = str(job.get("hookStyle") or "").upper()
    if s in HOOK_STYLES:
        return s
    t = template.upper()
    if t.startswith("T2") or t.startswith("T4"):
        return "B"
    return "A"


def _wrap_items(items, key, em, maxw):
    """items: list of (kind, value). Wrap into lines of [(kind, value, width)] by words."""
    E = em * 1.0
    words = []  # each word = list of pieces (no spaces inside)
    for kind, val in items:
        if kind == "e":
            if words:
                words[-1].append(("e", val, E + 6))
            else:
                words.append([("e", val, E + 6)])
        else:
            parts = re.split(r"(\s+)", val)
            for k, part in enumerate(parts):
                if not part:
                    continue
                if part.isspace():
                    words.append([])
                    continue
                if not words:
                    words.append([])
                words[-1].append(("t", part, tw(key, em, part)))
    words = [w for w in words if w]
    sp = tw(key, em, " ")
    lines, cur, curw = [], [], 0.0
    for w in words:
        ww = sum(p[2] for p in w)
        add = ww + (sp if cur else 0)
        if cur and curw + add > maxw:
            lines.append(cur); cur, curw = [], 0.0
            add = ww
        if cur:
            cur.append(("s", " ", sp))
        cur.extend(w)
        curw += add
    if cur:
        lines.append(cur)
    return lines


def hook_graphics(ass: Ass, overlays: list, text: str, style: str, start: float, end: float, template: str):
    """Draws the hook; returns (top, bottom) of the box area so captions can stay clear of it."""
    if not text.strip():
        return None
    key, em, tcol, bcol, rad, pad, maxw, cy, lh = HOOK_STYLES[style]
    items = split_emoji(text.upper().strip())
    lines = _wrap_items(items, key, em, maxw - 2 * pad)
    pitch = em * lh
    cy = below_chin(cy, len(lines) * pitch / 2 + pad, start, end, low=1300)
    widths = [sum(p[2] for p in ln) for ln in lines]
    two_pills = template.upper().startswith("T4") and style == "B" and len(lines) > 1
    if two_pills:
        cy = 1000
        pill_h = pitch + 2 * pad
        total = len(lines) * pill_h + (len(lines) - 1) * 16
        tops = [cy - total / 2 + i * (pill_h + 16) for i in range(len(lines))]
        for i, wdt in enumerate(widths):
            bw = wdt + 2 * pad
            ass.box(20, start, end, 540 - bw / 2, tops[i], bw, pill_h, rad, bcol, extra="\\fad(0,150)")
        centers = [t + pill_h / 2 for t in tops]
        extent = (tops[0], tops[-1] + pill_h)
    else:
        bw = max(widths) + 2 * pad
        bh = len(lines) * pitch + 2 * pad
        top = cy - bh / 2
        ass.box(20, start, end, 540 - bw / 2, top, bw, bh, rad, bcol, extra="\\fad(0,150)")
        centers = [top + pad + pitch * (i + 0.5) for i in range(len(lines))]
        extent = (top, top + bh)
    for ln, wdt, ly in zip(lines, widths, centers):
        x = 540 - wdt / 2
        run, run_x = "", x
        for kind, val, w in ln + [("end", "", 0)]:
            if kind in ("t", "s"):
                if not run:
                    run_x = x
                run += val
            else:
                if run.strip():
                    rw = tw(key, em, run)
                    ass.text(21, start, end, run_x + rw / 2, ly, run, key, em, tcol, extra="\\fad(0,150)")
                run = ""
                if kind == "e":
                    png = emoji_png(val)
                    if png:
                        overlays.append({"png": str(png), "cx": x + 6 + em * 0.45, "cy": ly - em * 0.03,
                                         "size": int(em * 0.9), "start": start, "end": end, "pop": False})
            x += w
    return extent


FACE: dict = {"chin": None, "shift": []}   # set by build(): lowest chin (px), widget windows that move the speaker


def below_chin(cy: float, half_h: float, gs: float, ge: float, low: float = 1500) -> float:
    """Captions sit on the chest, never on the mouth / chin (also while a widget has moved the speaker down)."""
    if not FACE["chin"]:
        return cy
    dy = max([w["dy"] for w in FACE["shift"] if gs < w["end"] and ge > w["start"]], default=0)
    return min(max(cy, FACE["chin"] + dy + 24 + half_h), max(cy, low))


def clear_of_hook(cy: float, half_h: float, gs: float, avoid) -> float:
    """Move a caption block below the hook box while both are on screen."""
    if not avoid or gs >= avoid[0]:
        return cy
    _, top, bottom = avoid
    if cy + half_h < top - 12 or cy - half_h > bottom + 12:
        return cy
    return bottom + 28 + half_h


# ------------------------------------------------------------------ caption helpers
PROFANITY = re.compile(r"^(F)U(CK\w*)$|^(SH)I(T\w*)$|^(B)I(TCH\w*)$|^(D)A(MN\w*)$|^(A)S(S|SHOLE\w*)$", re.I)


def cap_word(w: str) -> str:
    w = w.replace("’", "'").strip()
    w = re.sub(r"^[^\w$#@'%]+|[^\w%'$+]+$", "", w).upper()
    m = PROFANITY.match(w)
    if m:  # brand-safe: F*CK, SH*T ...
        g = [x for x in m.groups() if x is not None]
        w = g[0] + "*" + g[1]
    return w


def word_kind(w: str) -> str:
    t = norm(w)
    if re.search(r"\d", t) or t in NUMBER_WORDS or t in NEGATIVE or t in EMPHASIS:
        return "pink"
    return "gold"


WEAK_END = {"the", "a", "an", "to", "of", "and", "or", "for", "in", "on", "at", "with", "your", "my", "our", "their",
            "is", "are", "be", "we", "you", "i", "they", "it", "that", "which", "will", "would", "can", "from", "by",
            "if", "but", "so", "as", "when", "this", "have", "has", "not", "no", "get", "top"}


def group_words(words, max_words, max_gap, sentence_break_min=1):
    """Caption groups: first hard breaks (pause, sentence end), then each run is split where it reads best:
    never a lone word at the end, and no group ending on a small word like "the" / "for" if it can be avoided."""
    runs, cur = [], []
    for w in words:
        if not cap_word(w["w"]):
            continue
        if cur and (w["s"] - cur[-1]["e"] > max_gap or (cur[-1]["w"].rstrip()[-1:] in ".?!"
                                                         and len(cur) >= sentence_break_min)):
            runs.append(cur); cur = []
        cur.append(w)
    if cur:
        runs.append(cur)
    ideal = max_words * 0.75
    groups = []
    for r in runs:
        n = len(r)
        best = [0.0] + [1e9] * n
        back = [0] * (n + 1)
        for j in range(1, n + 1):
            for i in range(max(0, j - max_words), j):
                k = j - i
                last = r[j - 1]["w"].rstrip()
                cost = best[i] + ((k - ideal) / max_words) ** 2 * 2 + 0.3
                if k == 1 and n > 1:
                    cost += 2.0
                if j < n:
                    cost += 1.6 if norm(last) in WEAK_END else 0.0
                    cost -= 0.8 if last[-1:] in ",;:" else 0.0
                if any(r[x]["w"].rstrip()[-1:] in ",;:" for x in range(i + 1, j - 1)):
                    cost += 0.5
                if cost < best[j]:
                    best[j], back[j] = cost, i
        cuts, j = [], n
        while j:
            cuts.append((back[j], j)); j = back[j]
        groups += [r[a:b] for a, b in reversed(cuts)]
    return groups


def group_times(groups, out_duration):
    times = []
    for i, g in enumerate(groups):
        s = g[0]["s"]
        nxt = groups[i + 1][0]["s"] if i + 1 < len(groups) else None
        e = g[-1]["e"] + 0.35
        if nxt is not None:
            e = nxt if nxt - g[-1]["e"] < 0.7 else min(e, nxt)
        times.append((s, min(max(e, s + 0.2), out_duration)))
    return times


def split_lines(tokens, widths, sp, maxw, force_two=False):
    total = sum(widths) + sp * (len(tokens) - 1)
    if (total <= maxw and not force_two) or len(tokens) < 2:
        return [list(range(len(tokens)))]
    best, bi = None, 1
    for k in range(1, len(tokens)):
        a = sum(widths[:k]) + sp * (k - 1)
        b = sum(widths[k:]) + sp * (len(tokens) - k - 1)
        score = max(a, b)
        if best is None or score < best:
            best, bi = score, k
    return [list(range(bi)), list(range(bi, len(tokens)))]


# ------------------------------------------------------------------ T1 captions
T1_KEY, T1_EM, T1_CY, T1_MAXW = "mont_xb", 78, 1500, 900


def t1_captions(ass: Ass, words, out_duration, avoid=None):
    geoms = []
    groups = group_words(words, 3, 0.30)
    times = group_times(groups, out_duration)
    sp = tw(T1_KEY, T1_EM, " ")
    pitch = T1_EM * 1.08
    color_toggle = 0
    for g, (gs, ge) in zip(groups, times):
        toks = [cap_word(w["w"]) for w in g]
        wid = [tw(T1_KEY, T1_EM, t) for t in toks]
        lines = split_lines(toks, wid, sp, T1_MAXW)
        cy = T1_CY if len(lines) == 1 else T1_CY - pitch / 2
        cy = clear_of_hook(cy, len(lines) * pitch / 2, gs, avoid)
        line_y = [cy + (i - (len(lines) - 1) / 2) * pitch for i in range(len(lines))]
        # geometry for emoji placement
        wpos = {}
        for li, idxs in enumerate(lines):
            lw = sum(wid[i] for i in idxs) + sp * (len(idxs) - 1)
            x = 540 - lw / 2
            for i in idxs:
                wpos[i] = (x + wid[i] / 2, line_y[li])
                x += wid[i] + sp
        maxw = max(sum(wid[i] for i in idxs) + sp * (len(idxs) - 1) for idxs in lines)
        top = line_y[0] - T1_EM * 0.45
        geoms.append({"start": gs, "end": ge, "top": top, "width": maxw, "words": g, "wpos": wpos})

        def build(active: int | None, color: str):
            parts = []
            for li, idxs in enumerate(lines):
                seg = []
                for i in idxs:
                    t = esc(toks[i])
                    if i == active:
                        seg.append(f"{{{c1(color)}\\fscx90\\fscy90\\t(0,80,\\fscx100\\fscy100)}}{t}"
                                   f"{{{c1(WHITE_CAP)}\\fscx100\\fscy100}}")
                    else:
                        seg.append(t)
                parts.append(" ".join(seg))
            return "\\N".join(parts)

        base = f"\\an5\\pos(540,{cy:.1f}){font_tags(T1_KEY, T1_EM)}\\bord0\\shad0\\q2"
        # soft drop shadow 0/3/8 px 50 % black (separate blurred layer)
        ass.add(30, gs, ge, f"{{\\an5\\pos(540,{cy + 3:.1f}){font_tags(T1_KEY, T1_EM)}\\bord0\\shad0\\q2"
                            f"\\c&H000000&\\alpha&H50&\\blur7}}{build(None, WHITE_CAP)}")
        for i, w in enumerate(g):
            s = w["s"] if i else gs
            e = g[i + 1]["s"] if i + 1 < len(g) else ge
            kind = word_kind(w["w"])
            if kind == "gold":
                color = GOLD
            else:
                color = PINK
            ass.add(31, s, e, f"{{{base}{c1(WHITE_CAP)}}}{build(i, color)}")
    return geoms


# ------------------------------------------------------------------ T2a captions
T2_KEY, T2_EM, T2_CY, T2_MAXW = "mont_bk", 64, 1230, 900


def pick_keyword(g) -> int:
    best, bi = -1, -1     # -1 = only small words: no highlight
    for i, w in enumerate(g):
        t = norm(w["w"])
        if not t or t in STOP:
            continue
        sc = len(t) + (10 if t in EMPHASIS or t in NEGATIVE or re.search(r"\d", t) or t in NUMBER_WORDS else 0)
        if sc > best:
            best, bi = sc, i
    return bi


def t2a_captions(ass: Ass, words, out_duration, avoid=None):
    geoms = []
    groups = group_words(words, 6, 0.35, sentence_break_min=2)
    times = group_times(groups, out_duration)
    sp = tw(T2_KEY, T2_EM, " ")
    pitch = T2_EM * 1.12
    shadow = "\\bord0\\shad0\\xshad0\\yshad4\\4c&H000000&\\4a&H00&"
    for g, (gs, ge) in zip(groups, times):
        toks = [cap_word(w["w"]) for w in g]
        wid = [tw(T2_KEY, T2_EM, t) for t in toks]
        lines = split_lines(toks, wid, sp, T2_MAXW, force_two=len(toks) >= 4)
        cy = below_chin(T2_CY, len(lines) * pitch / 2, gs, ge)
        cy = clear_of_hook(cy, len(lines) * pitch / 2, gs, avoid)
        line_y = [cy + (i - (len(lines) - 1) / 2) * pitch for i in range(len(lines))]
        kw = pick_keyword(g)
        wpos = {}
        for li, idxs in enumerate(lines):
            lw = sum(wid[i] for i in idxs) + sp * (len(idxs) - 1)
            x = 540 - lw / 2
            for i in idxs:
                cx = x + wid[i] / 2
                wpos[i] = (cx, line_y[li])
                ks = max(gs, g[i]["s"]) if i == kw else ge
                tags = f"{font_tags(T2_KEY, T2_EM)}{shadow}"
                if i == kw:
                    ass.add(41, gs, ks, f"{{\\an5\\pos({cx:.1f},{line_y[li]:.1f}){tags}\\c&HFFFFFF&}}{esc(toks[i])}")
                    bh = T2_EM * 0.70 + 26
                    ass.box(40, ks, ge, cx - wid[i] / 2 - 10, line_y[li] - 3 - bh / 2, wid[i] + 20, bh, 6, T2_PURPLE)
                    ass.add(41, ks, ge, f"{{\\an5\\pos({cx:.1f},{line_y[li]:.1f}){font_tags(T2_KEY, T2_EM)}"
                                        f"\\bord0\\shad0{c1(T2_YELLOW)}}}{esc(toks[i])}")
                else:
                    ass.add(41, gs, ge, f"{{\\an5\\pos({cx:.1f},{line_y[li]:.1f}){tags}\\c&HFFFFFF&}}{esc(toks[i])}")
                x += wid[i] + sp
        maxw = max(sum(wid[i] for i in idxs) + sp * (len(idxs) - 1) for idxs in lines)
        geoms.append({"start": gs, "end": ge, "top": line_y[0] - T2_EM * 0.45, "bottom": line_y[-1] + T2_EM * 0.5, "width": maxw, "words": g,
                      "wpos": wpos})
    return geoms


# ------------------------------------------------------------------ beats -> section chips
def parse_beats(job: dict) -> list[dict]:
    out = []
    for b in job.get("scriptBeats") or []:
        say, label = "", ""
        if isinstance(b, dict):
            say = str(b.get("say") or b.get("text") or b.get("script") or "")
            label = str(b.get("onScreen") or b.get("on_screen") or b.get("onScreenText") or b.get("label")
                        or b.get("title") or "")
        else:
            s = str(b)
            m = re.search(r'say:\s*"?(.*?)"?\s*(\||$)', s, re.I)
            say = m.group(1) if m else re.sub(r"^\s*(HOOK|BEAT \d+|CTA)[^:]*:\s*", "", s, flags=re.I)
            m = re.search(r'on-?screen(?: text)?:\s*"?(.*?)"?\s*(\||$)', s, re.I)
            label = m.group(1) if m else ""
        out.append({"say": say.strip(), "label": label.strip()})
    return out


def chips_from_beats(beats: list[dict]) -> list[dict]:
    numbered = []
    for i, b in enumerate(beats):
        m = re.match(r"\s*(?:NUMBER|NO\.?|#|STEP|TIP|POINT)?\s*0?(\d{1,2})\s*[—:.)\-–]+\s*(.+)", b["label"], re.I)
        if m and re.match(r"\s*(NUMBER|NO|#|STEP|TIP|POINT|0?\d)", b["label"], re.I):
            numbered.append({"beat": i, "n": int(m.group(1)), "label": m.group(2)})
    if len(numbered) < 2:
        cands = [i for i, b in enumerate(beats) if i > 0 and not re.search(r"\bcomment\b", b["say"], re.I)]
        if not (2 <= len(cands) <= 5):
            return []
        numbered = [{"beat": i, "n": k + 1, "label": beats[i]["label"]} for k, i in enumerate(cands)]
    for c in numbered:
        lab = re.sub(r"[\"“”]", "", c["label"]).strip()
        if not lab:
            lab = " ".join(beats[c["beat"]]["say"].split()[:3])
        lab = re.sub(r"\s+", " ", lab).upper()
        if len(lab) > 34:
            lab = " ".join(lab[:34].split()[:-1]) or lab[:34]
        c["label"] = lab
    return numbered[:5]


CHIP_MIN_COVERAGE = 0.55   # weighted share of the beat's key words found in the speech window
CHIP_MIN_HITS = 2          # at least this many key words must be heard


def _key_words(say: str) -> list[str]:
    return list(dict.fromkeys(t for t in (norm(x) for x in say.split()) if len(t) >= 3 and t not in STOP))


def _same_word(a: str, b: str) -> bool:
    if a == b:
        return True
    if min(len(a), len(b)) >= 3 and (a.startswith(b) or b.startswith(a)) and abs(len(a) - len(b)) <= 2:
        return True  # llc / llcs, fund / funds
    if min(len(a), len(b)) >= 4:
        from difflib import SequenceMatcher
        return SequenceMatcher(None, a, b).ratio() >= 0.8  # whisper spelling slips
    return False


def match_beats(chips, beats, words, out_duration):
    """Find where each chip's beat is spoken. Only confident matches get a chip.
    Returns (matched_chips, skipped) - skipped items carry the reason and score for result.json."""
    toks = [norm(w["w"]) for w in words]
    keys = {c["beat"]: _key_words(beats[c["beat"]]["say"]) for c in chips}
    matched, skipped, ptr = [], [], 0
    for c in chips:
        kw = keys[c["beat"]]
        others = set().union(*[set(v) for b, v in keys.items() if b != c["beat"]]) if len(keys) > 1 else set()
        weight = {k: (2 if k not in others else 1) for k in kw}
        distinct = [k for k in kw if weight[k] == 2]
        info = {"n": c["n"], "label": c["label"]}
        if len(kw) < CHIP_MIN_HITS:
            skipped.append({**info, "reason": "script beat has too few key words to match", "score": 0.0})
            continue
        win_len = min(30, max(8, len(beats[c["beat"]]["say"].split()) + 4))
        total_w = sum(weight.values())
        best = None  # (coverage, -span, -start, start, hits, distinct hits)
        for j in range(ptr, len(toks)):
            win = toks[j:j + win_len]
            pos = {k: [i for i, t in enumerate(win) if _same_word(k, t)] for k in kw}
            found = [k for k in kw if pos[k]]
            if not found:
                continue
            cov = sum(weight[k] for k in found) / total_w
            # smallest stretch of speech holding one of each found key word -> where the beat really is
            span = (len(win) + 1, 0)
            for a in sorted({i for k in found for i in pos[k]}):
                ends = [min((i for i in pos[k] if i >= a), default=None) for k in found]
                if None not in ends and max(ends) - a < span[0]:
                    span = (max(ends) - a, a)
            if span[0] > len(win):
                continue
            cand = (round(cov, 6), -span[0], -(j + span[1]), j + span[1], len(found),
                    sum(1 for k in found if k in distinct))
            if best is None or cand[:3] > best[:3]:
                best = cand
        cov, bj, hits, dhits = (best[0], best[3], best[4], best[5]) if best else (0.0, None, 0, 0)
        ok = bj is not None and cov >= CHIP_MIN_COVERAGE and hits >= CHIP_MIN_HITS and (dhits >= 1 or not distinct)
        if ok:
            matched.append({**c, "start": words[bj]["s"], "matched": True, "score": round(cov, 2)})
            ptr = bj + 1
        else:
            why = ("no confident match in the speech" if bj is None or cov < CHIP_MIN_COVERAGE or hits < CHIP_MIN_HITS
                   else "only words shared with other points were heard")
            skipped.append({**info, "reason": why, "score": round(cov, 2)})
    matched.sort(key=lambda c: c["start"])
    for i, c in enumerate(matched):
        c["end"] = matched[i + 1]["start"] if i + 1 < len(matched) else out_duration
    return matched, skipped


def chip_graphics(ass: Ass, chips, total: int, min_start: float):
    H_, CY = 90, 190
    for c in chips:
        s, e = max(c["start"], min_start), c["end"]
        if e - s < 0.5:
            continue
        em = 40
        lw = tw("mont_xb", em, c["label"])
        while lw > 660 and em > 26:
            em -= 2
            lw = tw("mont_xb", em, c["label"])
        circle, dot, dgap = 62, 12, 10
        dots_w = total * dot + (total - 1) * dgap
        w = 14 + circle + 20 + lw + 28 + dots_w + 30
        x0, y0 = 540 - w / 2, CY - H_ / 2
        mv = lambda x, y: f"\\move({x:.1f},{y - 16:.1f},{x:.1f},{y:.1f},0,200)\\fad(200,150)"
        ass.add(50, s, e, f"{{\\an7{mv(x0, y0)}\\shad0\\bord2\\3c&H3A98C6&{c1(CHIP_FILL)}\\p1}}{rrect(w, H_, 45)}{{\\p0}}")
        cx0 = x0 + 14
        ass.add(51, s, e, f"{{\\an7{mv(cx0, CY - circle / 2)}\\shad0\\bord0{c1('#DCC163')}\\p1}}"
                          f"{rrect(circle, circle, circle / 2)}{{\\p0}}")
        ass.add(52, s, e, f"{{\\an5{mv(cx0 + circle / 2, CY)}{font_tags('mont_bk', 27)}\\bord0\\shad0"
                          f"{c1(CHIP_FILL)}}}{c['n']:02d}")
        lx = cx0 + circle + 20
        ass.add(52, s, e, f"{{\\an5{mv(lx + lw / 2, CY)}{font_tags('mont_xb', em)}\\bord0\\shad0"
                          f"{c1('#FFFFFF')}}}{esc(c['label'])}")
        dx = lx + lw + 28
        for k in range(total):
            colr = DOT_PINK if k + 1 == c["n"] else DOT_GREY
            ass.add(52, s, e, f"{{\\an7{mv(dx, CY - dot / 2)}\\shad0\\bord0{c1(colr)}\\p1}}{rrect(dot, dot, dot / 2)}"
                              f"{{\\p0}}")
            dx += dot + dgap


def _dashed_rect(w, h, dash=14, gap=9, th=3):
    parts = []
    def seg_h(y, x0, x1):
        x = x0
        while x < x1:
            xe = min(x + dash, x1)
            parts.append(f"m {x:.1f} {y:.1f} l {xe:.1f} {y:.1f} {xe:.1f} {y + th:.1f} {x:.1f} {y + th:.1f}")
            x += dash + gap
    def seg_v(x, y0, y1):
        y = y0
        while y < y1:
            ye = min(y + dash, y1)
            parts.append(f"m {x:.1f} {y:.1f} l {x + th:.1f} {y:.1f} {x + th:.1f} {ye:.1f} {x:.1f} {ye:.1f}")
            y += dash + gap
    seg_h(0, 0, w); seg_h(h - th, 0, w); seg_v(0, 0, h); seg_v(w - th, 0, h)
    return " ".join(parts)


def list_slate(ass: Ass, n: int, s: float, e: float):
    CW, CH, CX = 880, 400, 540
    CY = min(1240, max(1100, (FACE["chin"] or 0) + 24 + CH / 2))     # below the chin, above the captions
    mv = lambda x, y: f"\\move({x:.1f},{y + 40:.1f},{x:.1f},{y:.1f},0,200)\\fad(200,150)"
    ass.add(60, s, e, f"{{\\an7{mv(CX - CW / 2, CY - CH / 2)}\\shad0\\bord2\\3c&H3A98C6&{c1(CARD_FILL)}\\p1}}"
                      f"{rrect(CW, CH, 20)}{{\\p0}}")
    num, word = str(n), "THINGS"
    nw, ww = tw("mont_bk", 190, num), tw("mont_bk", 92, word)
    rowx = CX - (nw + 30 + ww) / 2
    ry = CY - 70
    ass.add(61, s, e, f"{{\\an5{mv(rowx + nw / 2, ry)}{font_tags('mont_bk', 190)}\\bord0\\shad0{c1('#DFCC6B')}}}{num}")
    ass.add(61, s, e, f"{{\\an5{mv(rowx + nw + 30 + ww / 2, ry + 18)}{font_tags('mont_bk', 92)}\\bord0\\shad0"
                      f"{c1('#FAFDFA')}}}{word}")
    bw, bh, g = 120, 84, 26
    k = min(n, 5)
    bx = CX - (k * bw + (k - 1) * g) / 2
    by = CY + 105
    for i in range(k):
        ass.add(61, s, e, f"{{\\an7{mv(bx, by - bh / 2)}\\shad0\\bord0{c1(CARD_GOLD)}\\p1}}{_dashed_rect(bw, bh)}"
                          f"{{\\p0}}")
        ass.add(62, s, e, f"{{\\an5{mv(bx + bw / 2, by)}{font_tags('mont_xb', 44)}\\bord0\\shad0{c1('#DFCC6B')}}}"
                          f"{i + 1:02d}")
        bx += bw + g


# ------------------------------------------------------------------ stamp
def stamp_graphics(ass: Ass, words, hook_end, out_duration):
    stamps, last = [], -99.0
    for w in words:
        t = norm(w["w"])
        if t in PUNCH and w["s"] >= hook_end + 0.1 and w["s"] - last >= 3.5:
            s, e = w["s"], min(out_duration, w["s"] + 0.9)
            text = cap_word(w["w"])
            em = 84
            tw_ = tw("mont_bk", em, text)
            bw, bh = tw_ + 80, em * 0.70 + 52
            cx, cy = 540, 1190
            rot = f"\\org({cx},{cy})\\frz8\\fscx140\\fscy140\\t(0,120,\\fscx100\\fscy100)\\fad(0,120)"
            ass.add(70, s, e, f"{{\\an5\\pos({cx},{cy}){rot}\\shad0\\bord0{c1(STAMP)}\\p1}}{rrect(bw, bh, 14)}{{\\p0}}")
            ass.add(71, s, e, f"{{\\an5\\pos({cx},{cy + 2}){rot}{font_tags('mont_bk', em)}\\bord0\\shad0"
                              f"{c1('#FFFFFF')}}}{esc(text)}")
            stamps.append((s, e))
            last = s
    return stamps


# ------------------------------------------------------------------ counter (optional, T1)
def counter_graphics(ass: Ass, counter: dict, hook_end: float):
    try:
        to = float(counter.get("to"))
    except Exception:
        return
    frm = float(counter.get("from", to * 0.6))
    pre, suf = counter.get("prefix", "$"), counter.get("suffix", "+")
    label = str(counter.get("label", "YOUR BUSINESS MAKES")).upper()
    ass.add(80, 0, hook_end, f"{{\\an5\\pos(540,170){font_tags('mont_sb', 33)}\\fsp6.6\\bord0\\shad0"
                             f"{c1('#FFFFFF')}\\fad(0,150)}}{esc(label)}")
    steps = 24
    for k in range(steps + 1):
        s = 1.6 * k / steps
        e = 1.6 * (k + 1) / steps if k < steps else hook_end
        p = 1 - (1 - k / steps) ** 3  # ease-out
        val = f"{pre}{int(round(frm + (to - frm) * p)):,}{suf}"
        for band, colr in enumerate(["#E4C96A", "#D6B655", "#C09739"]):
            y0 = 250 - 60 + band * 40
            ass.add(81, s, e, f"{{\\an5\\pos(540,250){font_tags('mont_bk', 150)}\\bord0\\shad0{c1(colr)}"
                              f"\\clip(0,{y0},1080,{y0 + 40 if band < 2 else 400})}}{val}")
        ass.add(80, s, e, f"{{\\an5\\pos(540,254){font_tags('mont_bk', 150)}\\bord0\\shad0\\c&H000000&"
                          f"\\alpha&H90&\\blur8}}{val}")


# ------------------------------------------------------------------ emoji pops
def emoji_for(word: str) -> str | None:
    t = norm(word)
    for keys, stem in EMOJI_MAP:
        if t in keys:
            return stem
    return None


def emoji_pops(geoms, stamps, hook_end, out_duration, size=132, busy=()):
    pops, last_t, last_by = [], -99.0, {}
    for g in geoms:
        for i, w in enumerate(g["words"]):
            stem = emoji_for(w["w"])
            if not stem:
                continue
            s = w["s"]
            e = s + 0.8
            if s < hook_end + 0.1 or e > out_duration or s - last_t < 2.2 or s - last_by.get(stem, -99) < 6:
                continue
            if any(not (e <= a or s >= b) for a, b in list(stamps) + list(busy)):
                continue
            png = emoji_png(stem)
            if not png:
                continue
            cx, _ = g["wpos"].get(i, (540, 0))
            cx = min(max(cx, 110 + size / 2), 900 - size / 2)
            cy = g["top"] - size / 2 - 18
            dy = max([x["dy"] for x in FACE["shift"] if s < x["end"] and e > x["start"]], default=0)
            if FACE["chin"] and cy - size / 2 < FACE["chin"] + dy and g.get("bottom"):
                cy = g["bottom"] + size / 2 + 14     # would sit on the face: show it under the caption
            pops.append({"png": str(png), "cx": cx, "cy": cy, "size": size, "start": round(s, 3),
                         "end": round(e, 3), "pop": True, "word": w["w"]})
            last_t, last_by[stem] = s, s
    return pops


# ------------------------------------------------------------------ main entry
def build(job: dict, words: list[dict], out_duration: float, template: str, ass_path: Path,
          face: dict | None = None, scenes: list | None = None) -> dict:
    FACE["chin"] = (face or {}).get("chin")
    FACE["shift"] = list(scenes or [])
    ass = Ass()
    overlays: list[dict] = []
    t = template.upper()
    hook_end = min(out_duration, 6.0 if t.startswith("T4") else 3.3)
    style = hook_style_for(t, job)
    ext = hook_graphics(ass, overlays, str(job.get("hookText") or ""), style, 0.0, hook_end, t)
    avoid = (hook_end, ext[0], ext[1]) if ext else None
    if t.startswith("T1") and isinstance(job.get("counter"), dict):
        counter_graphics(ass, job["counter"], hook_end)

    if t.startswith("T2"):
        geoms = t2a_captions(ass, words, out_duration, avoid)
    else:
        geoms = t1_captions(ass, words, out_duration, avoid)

    chips, skipped, decision = [], [], "no numbered points in the script"
    stamps = []
    if t.startswith("T1"):
        beats = parse_beats(job)
        planned = chips_from_beats(beats)
        if planned and not words:
            skipped = [{"n": c["n"], "label": c["label"], "reason": "no transcript", "score": 0.0} for c in planned]
            decision = "no chips: no transcript to match against"
        elif planned:
            chips, skipped = match_beats(planned, beats, words, out_duration)
            if len(chips) < 2:
                n_ok = len(chips)
                skipped += [{"n": c["n"], "label": c["label"], "reason": "fewer than 2 points matched",
                             "score": c["score"]} for c in chips]
                skipped.sort(key=lambda c: c["n"])
                chips = []
                decision = f"no chips/slate: only {n_ok} of {len(planned)} points matched the speech"
            else:
                decision = f"{len(chips)} of {len(planned)} chips shown (matched in the speech)"
                # dots + slate keep the script's point count; unmatched points just get no chip
                # a widget uses the same space at the top: the chip steps aside for it
                shown = []
                for c in chips:
                    a = max(c["start"], hook_end)
                    for x in sorted(scenes or [], key=lambda x: x["start"]):
                        if x["start"] < c["end"] and x["end"] > a:
                            shown.append({**c, "start": a, "end": x["start"]}); a = x["end"]
                    shown.append({**c, "start": a})
                chip_graphics(ass, shown, len(planned), min_start=hook_end)
                first = chips[0]["start"]
                s = max(hook_end + 0.1, first - 1.7)
                e = first + 0.2
                if e - s >= 0.9 and not any(x["start"] < e and x["end"] > s for x in scenes or []):
                    list_slate(ass, len(planned), s, e)
        stamps = stamp_graphics(ass, words, hook_end, out_duration)
    pops = emoji_pops(geoms, stamps, hook_end, out_duration, busy=[(x["start"], x["end"]) for x in scenes or []])
    overlays.extend(pops)
    ass_path.write_text(ass.render(), encoding="utf-8")
    return {"hook_style": style, "hook_end": hook_end, "caption_groups": len(geoms),
            "chips": [{k: c[k] for k in ("n", "label", "start", "score") if k in c} for c in chips],
            "chips_matched": [{k: c[k] for k in ("n", "label", "start", "score") if k in c} for c in chips],
            "chips_skipped": skipped, "chips_decision": decision,
            "stamps": len(stamps), "emoji": [{"word": p["word"], "png": Path(p["png"]).name, "t": p["start"]}
                                             for p in pops], "overlays": overlays}

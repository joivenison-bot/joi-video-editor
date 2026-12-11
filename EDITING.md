# Joi Hunt (@joihunt_esq) — Reel editing style guide

Built 2026-12-11 (T-7fca0924) from public data only: 100 latest reels scraped with Apify `apify/instagram-reel-scraper`
(`data/ig-reels-2026-12-11.json`, 98 non-pinned reels 2026-10-23 → 2026-12-10, plus 2 pinned), all 92 reel covers
viewed, 16 reels downloaded and checked frame by frame (1 frame/2 s + 4 frames/s for the first 3 s), audio transcribed
with faster-whisper (word timestamps) for pacing. Colours are hex values picked from the frames.
Reference frames: `assets/style-frames/` (cited below as `[F01]` … `[F24]`).

> Important: Joi does **not** have one single editing style. Her feed mixes 6 recurring "templates", made by
> different editors (her own phone edits, the `thebank_university` team, podcast editors, a motion-graphics editor).
> An automated editor should pick the template by content type (section 3) and then apply that template's spec
> exactly (section 10). Numbers are measured on 720×1280 frames and given here scaled to **1080×1920**.

---

## 1. The numbers (98 non-pinned reels, 2026-10-23 → 2026-12-10)

| Metric | Value |
|---|---|
| Volume | ~2 reels/day (98 in 49 days); 22 are posted from a partner's account (podcasts, `theepimediagroup`); 44 are collabs (co-author), mostly with `thebank_university` |
| Plays | median **5.9K**, mean 56.5K (a few big hits) |
| Length | median **60 s**; 10th pct 23 s, 90th pct 146 s. Buckets: <15 s 5, 15–30 s 14, 30–60 s 30, 60–90 s 21, 90–180 s 26, 180 s+ 4 |
| Plays by length | **<20 s: median 19.2K** · 20–45 s: 5.9K · 45–90 s: 5.2K · 90–180 s: 5.5K · 180 s+: 17K (n=4, podcast/live) |
| Delivered size | 720×1280 (47), 640×1136 (28), 1080×1920 and larger (~18); all 9:16 except 1 |
| Audio | 79 "Original audio"; 14 licensed songs/trend sounds (median **19.7K** plays vs 5.9K overall) |
| CTA | 41 of 76 own reels say **Comment "KEYWORD"** in the caption; top keyword **BANK** (13), then LIST, REVENUE (5), BLACK (4), CONSULT (3) |

### What the TOP 10 by plays have in common
(733K "America THANK YOU", 326K "Girrrl come on", 172K car-business podcast clip, 130K "5 LLC mistakes", 119K
"Narcissist", 67K "Watch Me Become" era, 62K "A business is like a baby", 53K repost, 46K "Which business owner",
41K "God may take you the LONG way")
1. **Text on screen from frame 0** — all 8 of the top 10 whose cover/video we could load open with a text box or caption already visible; no logo, no intro (2 could not be loaded).
2. **Short**: median 51 s vs 64 s for the rest; 3 of the 10 are under 20 s.
3. **5 of 10 use a licensed / trending song** with Joi dancing, walking or reacting (vs 9 of the other 88).
4. **Personality first**: 6 of 10 are lifestyle/faith/story; the education hits are a **numbered list over a dance**
   (130K) and a **studio explainer with B-roll** (62K).
5. Only 3 of the 10 have a comment-keyword CTA. Reach comes from personality reels; keyword CTAs live on education reels.

---

## 2. Who she is on camera (constant across all templates)

- Short black pixie cut, bold pink/red lipstick, long white/pink-tip stiletto nails, statement glasses or oversized
  sunglasses, gold watch/earrings, leopard/fur/houndstooth outfits. Faces camera directly, gestures a lot with hands.
- **Pink foam wireless mic** (DJI-style transmitter with a hot-pink windscreen) held at the chin in most talking-head
  reels [F04][F10][F13][F21] — it is part of the look; don't crop it out.
- Locations: **car selfie** (driver seat, sunglasses) [F01]; **office studio** (framed bar licences/certificates,
  pink tufted chair, teal wall) [F09][F10][F13]; **home** (abstract colourful painting, green velvet chairs) [F15]
  [F22]; **white studio with palms** [F17]; **green-screen stage** [Dfqk7z6x87i]; podcast sets; events/Harvard.
- Framing (talking head): face in the **upper-middle third**, eyes at ~28–33% of frame height, head top at ~5–10%,
  mic and hands in the middle third. The lower 30% stays free for text. Selfie reels are **mirrored front camera**
  (text on clothes reads backwards) [F18].

---

## 3. The 6 templates (pick by content type)

| # | Template | Use for | Examples (plays) | Ref frames |
|---|---|---|---|---|
| T1 | **Bankable Motion** — talking head + emerald/gold/pink motion graphics, karaoke captions | Education (funding, bankable, LLC) with a 3-point list; offer promos | DfLS9zURZn5 (5.3K), DfFrurYRnp4 (6.5K), DfVMFKMR2eW, "Airport Fit Check" covers (DgeRksatDGf, Dfr5kjbRtDk, DfD53kXxr2J) | F01–F08, F24 |
| T2 | **Studio Explainer** (`thebank_university` collab) — office set, title box hook, captions + stock/AI B-roll every 2–4 s | Legal how-tos (capital contribution, copyright, LLC changes, trusts) | Dfz85j3RfPL (62K), DgYlgWfx0Qd (32K), DfkeEMFx11D (10.8K), Dgf_XQoxeoX (4.7K) | F09–F14 |
| T3 | **Dance + List** — trending song, Joi dancing, title box then one numbered tip box every ~3 s | Quick lists ("5 mistakes…", "grants", "4 things before year end") | DfdvOZGxsmV (130K), DfpvdIKxHwF (32K), Dfqk7z6x87i (18K) | F15–F17 |
| T4 | **Raw Selfie Talk** — one take, phone front camera, hook text in 2 white pills, no captions after | Faith, motivation, mindset, story | DgtIr2ExTKU (5.9K), Dgq5KUlR1mP (7.2K), DglhH34xkv4 | F18 |
| T5 | **Story on Screen** — the story is told in text boxes over ambient/trend footage; ends with Comment pill | Divorce/DV comeback story, "Watch Me Become" | DgTR61VxxEa (67K) | F19–F20 |
| T6 | **Lifestyle Trend / POV** — licensed song, one line of text the whole time | Fit checks, POV jokes, reactions, celebrations | DgjEGWjx3Dz (326K), DfWILkBxcgC (734K), DgbjsWWRz0g (119K), DfR33McxAN9 (41K) | F22 |

Also in her feed but **not to copy** (made by others): podcast clips (Social Proof, Love You Moore, PRST — partner
branding/captions) and the AI-cinematic book series "From Broken to the Bank" (DflP83NxUlp, small centred serif
subtitles on AI footage, end card "FROM BROKEN TO THE BANK — Ch. 2") [F23].

Measured median plays by template (small samples, for direction only): T1 3.4K (9 reels) · T2 5.1K (8) ·
T3 32K (3) · T5/T6 hand-picked hits 119K (5).
**Takeaway:** T1 is the most "branded" look but performs below her median so far; T3/T5/T6 reach the most people;
T2 is her best-performing education format with speech.

---

## 4. Hook (first 0–3 s) — rules that hold across all templates

- **Speech starts at once**: first word at 0.00 s in 11 of 12 transcribed reels (0.66 s in the other). No intro, no logo, no title card.
- A **hook text box is visible from frame 0** and stays **3–8 s** (T1 2–4 s, T2 3–5 s, T4 6–8 s, T6/T5 the whole reel or until the next story line).
- Hook text = pain or promise in ≤ 9 words, often a question or "HOW TO…", in CAPS, with **1–2 emoji at the end**:
  "WHY YOU KEEP GETTING DENIED FUNDING🚫🚫" [F01] · "HOW TO LEGALLY PUT MONEY INTO YOUR BUSINESS📄" [F09] ·
  "HOW TO OWN YOUR LOGO, PHOTOS, and VIDEOS📝" [F11] · "WHAT TO DO WITH YOUR LLC WHEN YOU MOVE STATES" ·
  "HAVE AN LLC/CORP? DO THESE 4 THINGS BEFORE THE YEAR ENDS✅" · "STOP ASKING GOD WHY….. ASK HIM WHAT'S NEXT💯" [F18] ·
  "4 MISTAKES THAT WILL GET YOU DENIED BUSINESS FUNDING🚫" [F15].
- Hook box styles seen (pick one per template, section 10):
  - **Black box, white serif caps** (T1, T3, T5) — box `#000000`, text `#FFFFFF`, serif, centred [F01][F16].
  - **White rounded box, black bold sans caps** (T2, T4) — box `#FFFFFF`, text `#111111`, radius ≈ 12 px [F12][F18].
  - **Mint box, dark-green serif caps** (T2, T3) — box `#CBFEE2`, text `#12502E` [F11][F17].
- T1 extra: an animated **number counter** at the top: "YOUR BUSINESS MAKES" (small letter-spaced white caps) over
  "$66,000+" counting up to "$100,000+" in gold gradient during 0–1.6 s [F01][F24].
- Spoken hook pattern: "[Your situation], but [pain]" → "Your business makes six figures, but you keep getting
  denied…" / "Are you wanting to start or scale…" / "If you have an old LLC…".

---

## 5. Captions / subtitles (per template)

| | T1 Bankable Motion | T2a Studio (purple) | T2b Studio (kinetic) | T7 Promo selfie | T3/T5 boxes |
|---|---|---|---|---|---|
| Unit | 2–3 words, current word highlighted (karaoke) | 2 lines × 2–4 words, one keyword highlighted | 1–3 words that pop in one by one, scattered | 1–3 words (phrase) | full sentence per box |
| Font (closest Google font) | **Montserrat ExtraBold/Black** | **Montserrat Black** (heavy shadow) | Inter Medium (plain words) + **Montserrat Black Italic** with silver→teal gradient for the keyword | **Source Serif 4 Bold** (alt. Fraunces 600) | Source Serif 4 Regular (native IG/TikTok-style serif) |
| Casing | UPPERCASE | UPPERCASE | Title Case | lowercase / sentence case | sentence or caps |
| Size @1080×1920 | cap height ≈ 55 px → **font 78 px** | cap height ≈ 45 px → **font 64 px** | 70–110 px, keyword up to 2× | **font ≈ 100 px** | 46–58 px |
| Position (centre y) | **≈ 1560 px (81%)**, centred, max width 900 px | **≈ 1230 px (64%)**, over chest | anywhere around head/shoulders, 20–75% | **≈ 1335 px (70%)** | box centre 35–70% |
| Colours | base `#F8FCFE`; active word alternates **gold `#E1CB68`** and **hot pink `#D9137E`** | base white + black shadow; keyword **yellow `#FCEE00` on purple box `#943CD2`** | white `#FFFFFF`; keyword gradient silver `#D9DEE3` → teal `#4F8FA8` (approx.) | white + soft shadow | white on `#000000`, or `#12502E` on mint `#CBFEE2` |
| Outline / shadow | soft drop shadow (0,3,8 px, 50% black), no box | drop shadow 0,4,0 px black | none | soft shadow | solid box, no shadow |
| Animation | word-by-word colour switch, slight pop-in (90→100% scale, 80 ms) | phrase cut-on, keyword box snaps on | each word fades/scales in on its timestamp | cut-on per phrase | cut-on with the speech beat |

Refs: T1 [F01][F04][F05][F24] · T2a [F10] · T2b [F13][F14] · T7 [F21] · boxes [F16][F19].

---

## 6. Section slates & graphics (T1 "Bankable Motion" system)

All T1 graphics are cards/pills on top of the talking head; the face is never fully covered (cards sit at 45–75%
height, chips at the top 5–12%).

| Element | When | Look | Ref |
|---|---|---|---|
| **Number counter** | 0–1.6 s | "YOUR BUSINESS MAKES" white caps, letter-spacing ~0.2 em, ~33 px; value in gold gradient `#E4C96A`→`#C09739`, Montserrat Black ~110 px cap height ≈ 75 px; counts up, ends with "+" | F01 |
| **Credential card** | when she says her credentials (~8–12 s) | emerald card; "20+" big gold numerals counting up from 0, "YEARS AS AN ATTORNEY" white caps, sub-line "MULTI 7-FIGURE" pink + "BRICK & MORTAR ENTREPRENEUR" white | F02 |
| **Concept title** | on the big idea (~14 s) | "THE DIFFERENCE" small caps over *being* (gold italic script/serif) + **BANKABLE** (white Montserrat Black), thin gold underline drawn left→right | F03 |
| **List slate** | before the list (~20–22 s) | emerald card: big gold "3" + "THINGS" white; three dashed-outline boxes "01 02 03" in gold | F04 |
| **Section chip** (stays during each point) | whole point | top pill, dark green `#0C261A`, gold border, gold circle with "01", white caps label "CONSISTENT ADDRESS", progress dots (current = pink `#CD1C75`, others grey) | F05 |
| **Checklist tiles** | as she names items | dark tiles `#262E23` with gold border, gold check square `#E9C863`, title white caps + sub "SAME ADDRESS" grey caps; appear one by one on the word | F05 |
| **Mock UI cards** | to show the idea | cream card (address labels "ADDR A / ADDR B"), "BUSINESS BANK STATEMENT" card with green header and rows; personal items get a pink "PERSONAL" tag | F07 |
| **Stamp** | on the punch word | hot-pink `#EA0B87` rotated ≈ –8°, white caps "UNBANKABLE"/"DENIED", slams in (scale 140→100%) | F06 |
| **Gauge / icon** | risk/approval moments | emerald card "RISK TO THE BANK" with red-yellow-green gauge; gold bank icon "BANKS SAY YES" | F08 |
| **Pill CTA** | end | "COMMENT 'BANK'" style pill (no dedicated end card seen in T1) | — |

Card spec: fill linear gradient **`#194D33` (top) → `#143D2A` (bottom)**, border 2 px **gold `#C6983A`** (highlight
`#CED0A3`), corner radius ≈ 20 px, width ≈ 880 px (81%), centred x; gold numerals `#C6983A`/`#DFCC6B`; white `#FAFDFA`.
Cards enter with a fast slide-up + fade (≈ 200 ms) and leave with a fade (≈ 150 ms).
Other covers in this system use the same palette with **italic serif accent words** ("Fit Check", "why they buy",
"don't understand", "Money Formula") next to heavy white/gold caps, and small emerald pills ("MONEY MESSAGE",
"NO MIC · ON THE GO").

T2 graphics: full-screen **stock/AI B-roll** (money, handshakes, signing papers, courthouse, moving boxes, city),
**picture-in-picture** AI images (house, contract, capitol) in a rounded rectangle ≈ 50% width in the lower half
[F14], and **blur transitions** between shots. No branded cards.
T3/T5/T6: only native-style text boxes; emoji numbers 1️⃣2️⃣3️⃣4️⃣ start each tip [F16].
Logo: **no SYATB logo or watermark** in any of the 16 reels checked. Emoji used in on-screen text: 🚫 ✅ 💯 💰 🤑 📄 📝 ‼️ 🙏🏽.

---

## 7. Pacing

Measured with faster-whisper word timestamps (speech) and ffmpeg scene detection (cuts):

| Reel (template) | Length | Words/min | Gaps > 0.7 s | Longest pause | First word | Cut / shot change pattern |
|---|---|---|---|---|---|---|
| DfLS9zURZn5 (T1) | 84 s | **174** | **0** | 0.60 s | 0.00 s | jump cut on every pause; graphics change every ~3.5 s (23 shot/graphic changes) |
| Dfz85j3RfPL (T2a) | 72 s | **196** | 0 | 0.44 s | 0.00 s | B-roll in/out every ~2 s (39 changes) |
| DfkeEMFx11D (T2a) | 77 s | 162 | 1 | 0.76 s | 0.00 s | B-roll every ~2.2 s (34 changes) |
| DgYlgWfx0Qd (T2b) | 55 s | **201** | 0 | 0.64 s | 0.00 s | ~4 s per shot, PiP images on nouns |
| Dgf_XQoxeoX (T2b) | 91 s | 182 | 2 | 0.80 s | 0.66 s | ~3 s per shot |
| Dfqk7z6x87i (T3) | 21 s | song | – | – | – | one take; tip box changes every ~3–4 s |
| DgtIr2ExTKU (T4) | 145 s | 164 | **8** | 1.40 s | 0.00 s | one take + 3 cuts; natural pauses kept |
| DgTR61VxxEa (T5) | 53 s | 185 (conversation) | 3 | 0.84 s | 0.00 s | one take; text box changes every ~4–6 s |
| DgjEGWjx3Dz / DfWILkBxcgC (T6) | 49 / 77 s | song | – | – | – | one take (+ screenshots every ~4 s in DfWILkBxcgC) |

Edited talking heads run at **162–201 words/min (median ≈ 185)**; raw selfies keep natural pauses.

Rules that follow from the measurements:
- **Silence removal is tight** on edited talking heads: no pause longer than ~0.6–0.7 s survives (T1: 0 gaps > 0.7 s
  in 84 s). Use a jump cut on every pause > 0.35 s and keep 0.08–0.12 s padding around words.
- T1 changes framing on jump cuts: alternate **100% ↔ ≈115–120%** punch-in (visual estimate) every 1–3 cuts;
  punch-ins land on key words. No camera shake effects.
- T2 inserts **full-screen B-roll for 2–4 s** each time she names a concrete thing (money, contract, office); B-roll
  covers ~40% (Dfz85j3RfPL) to ~70% (DfkeEMFx11D) of the runtime; captions stay on top of the B-roll.
- T3 text boxes change every **~2–4 s** (one tip each), holding the whole tip until the next.
- T4/T5/T6: no cuts or 1–3 cuts; the content is the person, the song and the text.
- Music: between words the audio level stays high on the edited talking heads: DfLS9zURZn5 −23 dB in gaps vs −14 dB speech
  (9 dB under the voice), DgYlgWfx0Qd/Dgf_XQoxeoX −26/−28 dB (8–10 dB under), Dfz85j3RfPL/DfkeEMFx11D −15/−17 dB
  (only 1–3 dB under). True silence would be below −50 dB, so these reels carry a **continuous background bed**
  (music or room tone). This is a measurement, **not confirmed by ear** — if it is music, an instrumental bed about
  8–10 dB under the voice matches T1/T2b. T4 (DgtIr2ExTKU, outdoors): no song attached on IG, gaps at −21 dB =
  location noise; whether a bed was added is not confirmed.

---

## 8. Ending / CTA

- No dedicated end card in T1–T4. The CTA is **spoken in the last 3–6 s** ("…comment BANK and I'll send you the free
  training") and repeated in the post caption.
- T5 ends with a **white pill "Comment "BANK"⤵️"** right of centre (centre x ≈ 66%, y ≈ 82%) for the last ~3 s [F20].
- T3 ends with a tilted black box CTA ("GET MY GRANT BUNDLE TODAY💯", rotated ≈ –15°) [DfpvdIKxHwF, 24 s].
- Reels end 0–3 s after the last word (tail 0.0–3.4 s measured, median ≈ 1 s). No outro sting.

---

## 9. Post caption (copy) patterns

Measured on 76 own reels: median **369 characters** (25th pct 199, 75th pct 806); first line median 47 characters.
- **Line 1 = hook** with 1–3 CAPS words + emoji: "Making money & being bankable are two different things‼️",
  "Stop going into debt to start your business 🚫🚫", "Ownership is KEY🔑🔑🔑".
- **"." spacer lines** between blocks (38 of 76 captions).
- Lists with **1️⃣2️⃣3️⃣** or **✅** lines.
- CTA: **Comment "KEYWORD"** + **⤵️⤵️** (⤵️ is her #1 emoji: 70 uses; 37 captions end with it). Keyword is usually in
  quotes and caps.
- Emoji set (by frequency): ⤵️ 🏽(skin tone on 🙏🏽💃🏽💅🏽) ✅ 🙏🏽 ‼️ 💰 💯 🚫 🩷 🤑 ✔️ 🏦 💃🏽 🤯 🔥.
- Hashtags: **none in 59 of 76**; when used, 4–5 (#seeyouatthebank #thefirm #LLC #grants #businessgrants).
- Phrases: "See You At The Bank💰" (14), "Send this to your business bestie", "go WIN", "Baby…".

Five real examples (verbatim, trimmed only where marked):

1. DfdvOZGxsmV (130K, T3):
   ```
   Your LLC can be legally formed and STILL cost you business funding. 💰

   Here are 5 mistakes to avoid:🚫🚫

   1️⃣ Your LLC isn't in good standing.
   2️⃣ Your business information doesn't match across your documents.
   3️⃣ Your business bank account consistently has a negative ending daily balance.
   4️⃣ You're using a residential address as your corporate headquarters, which may not meet certain lenders' requirements.
   5️⃣ Your business structure doesn't match how you're operating.

   Getting an LLC is one thing. Building a business that's structured, protected, and positioned for funding is another.

   💰 Comment BANK for my FREE training on how to properly structure, fund, and grow your business.⤵️⤵️
   ```
2. DgYlgWfx0Qd (32K, T2):
   ```
   Updating your information is simple‼️
   .
   You can change the:

   ✅ name of the LLC
   ✅ Owners of the LLC
   ✅ Address of LLC

   For this reason I always suggest not closing LLC's just use them for another business.

   If you want step by step instructions on how to change your llc address comment "CORRECT" and I'll send you the link to my mini course with step by step directions ⤵️
   ```
3. DgTR61VxxEa (67K, T5):
   ```
   Welcome to the "Watch Me Become EVERYTHING I Was Supposed To Be" era ‼️
   .
   You've done the work 💯
   .
   Now trust your discernment , raise your standards , change your scenery, and give yourself permission to LIVE again. 🔥

   Your past had its moment. Now it's your turn💅🏽

   If you're ready to change your baNK account & business comment "WAITLIST" to get on my waiting list for my in person Comeback Conference⤵️⤵️

   Comment "BANK" to learn how to structure , fund & market your business to the Bank⤵️⤵️
   ```
4. DfLS9zURZn5 (T1):
   ```
   Making money & being bankable are two different things‼️

   Your business needs to LOOK a certain way in order to access capital.

   If you're tired of getting denied funding and ready to learn HOW to become bankable comment "BANK" to attend my FREE training⤵️⤵️
   ```
5. DgvUUI1xHQE (promo, first part):
   ```
   No one taught you the "Business" of running a business …. Until now🤑
   .
   I'm doing a FREE training breaking down the fundamentals of business ownership

   Comment "BANK"⤵️⤵️

   I've been practicing law & running multiple 7-figure businesses for the past 22 years, learning about all the good, the bad & ugly of business!

    I'm going over:

   1️⃣ How To Master The Art Of Business Structuring For Ultimate Asset Protection.
   2️⃣ How To Find Funding That Is Solely In Your Business EIN (With No Personal Guarantee)
   … (list continues to 5️⃣)
   ```

---

## 10. Editor spec (paste into an editing prompt / ffmpeg-ASS pipeline)

```
GLOBAL
- Canvas 1080x1920, 30 fps, H.264 High, yuv420p, AAC 48 kHz, -14 LUFS integrated, true peak -1 dB.
- No intro, no logo, no watermark. First spoken word at 0.00 s (trim everything before it).
- Safe area for text: x 60..1020, y 220..1560 (IG UI covers ~top 200 px, bottom ~360 px, right ~140 px).
- Keep the pink mic, hands and face visible; face in the upper-middle third (eyes at 28-33% height).
- End 1.0-1.5 s after the last word. CTA is spoken; matching Comment "KEYWORD" lives in the post caption.

SILENCE / CUTS (all talking-head templates)
- Remove pauses > 0.35 s (keep 0.10 s before and after each word). Result must have no gap > 0.6 s.
- Remove filler words ("um", "uh") and repeated false starts.
- T1 only: alternate scale 1.00 / 1.18 (crop centred on face) at every 2nd jump cut and on emphasis words.

HOOK (0.0-3.3 s)
- Hook text box on screen from frame 0 to 3.3 s (T4: to 6 s; T6: whole reel). <=9 words, CAPS, 1-2 emoji at end.
  Style A (T1/T3/T5): box #000000, text #FFFFFF, Source Serif 4 Regular 58 px, line-height 1.15, padding 28 px,
                      max width 760 px, centre x=540, centre y=1240.
  Style B (T2/T4):     box #FFFFFF radius 14, text #111111 Montserrat ExtraBold 50 px, padding 24 px,
                      max width 800 px, centre y=1160 (T2) / 1000 (T4, two separate pills, 16 px apart).
  Style C (T2/T3):     box #CBFEE2, text #12502E Source Serif 4 Regular 66 px, centre y=1060.
- T1 counter: "YOUR BUSINESS MAKES" Montserrat SemiBold 33 px, tracking +200, #FFFFFF, y=170;
  value Montserrat Black 150 px, vertical gradient #E4C96A -> #C09739, soft shadow, y=250;
  count up from 60% of the final value to the final value over 0.0-1.6 s (ease-out), then hold to 3.3 s.

CAPTIONS
- T1: words from whisper word timestamps; groups of 2-3 words; Montserrat ExtraBold 78 px, UPPERCASE,
      #F8FCFE, shadow 0/3/8 px rgba(0,0,0,.5); active word colour alternates #E1CB68 (gold) and #D9137E (pink)
      (pink on numbers/negatives/emphasis words, gold otherwise); centre y=1500 (max 1560), max width 900 px,
      2 lines max; active word pops 90%->100% in 80 ms.
- T2a: 2 lines x 2-4 words; Montserrat Black 64 px UPPERCASE white, shadow 0/4/0 #000; one keyword per group
      gets a box #943CD2 (radius 6, padding 6/10 px) with text #FCEE00; centre y=1230.
- T2b: one word at a time at its timestamp, scattered between y 300 and 1450; normal words Inter Medium 72 px
      Title Case white; 1 keyword per sentence Montserrat Black Italic 140 px with gradient #D9DEE3 -> #4F8FA8.
- T7 promo selfie: phrases of 1-3 words; Source Serif 4 Bold 100 px, lowercase/sentence case, white,
      shadow 0/2/10 px rgba(0,0,0,.45); centre y=1335.
- T3/T5: one sentence per box, Source Serif 4 Regular 46-58 px; black box #000000/white text, or mint box
      #CBFEE2/#12502E text; each tip starts with an emoji number 1️⃣ 2️⃣ 3️⃣ and ends with ✅ or 🚫.
      Box changes on the beat every 2-4 s; keep each tip on screen until the next.

T1 GRAPHICS (Bankable Motion)
- Card: 880 px wide, radius 20, fill gradient #194D33 -> #143D2A, border 2 px #C6983A, centre y=1100 (57%).
  Enter: slide up 40 px + fade 200 ms. Exit: fade 150 ms.
- Credential card on the credentials line: "20+" Montserrat Black gold #C6983A (counts up from 0 over 0.6 s),
  "YEARS AS AN ATTORNEY" white caps; sub-line pink #D9137E + white caps.
- List slate before the list: big gold number + "THINGS" white + dashed gold boxes "01 02 03".
- Section chip during each point: top pill y=190, height 90, fill #0C261A, border 2 px #C6983A, gold circle with
  number, white caps label Montserrat ExtraBold 40 px, progress dots (#CD1C75 current, grey ~#8A8F8A others - approx.).
- Checklist tiles: #262E23 with 2 px gold border, gold check square #E9C863, appear one per spoken item.
- Stamp on punch word: #EA0B87 box, white caps, rotate -8 deg, scale 140%->100% in 120 ms.
- Mock UI: cream #F6F1E4 cards with green #143D2A header; flagged rows tagged pink "PERSONAL".
- Accent words in titles: italic serif (Playfair Display Italic) in gold #E1CB68 next to Montserrat Black white.

T2 B-ROLL
- On every concrete noun (money, contract, signing, office, house, courthouse, moving, city), cut to full-screen
  B-roll for 2-4 s (or a rounded PiP image 540 px wide at centre y=1350); 40-70% of runtime is B-roll.
- Transition between A-roll and B-roll: 6-frame gaussian-blur dissolve. Captions stay on top.

AUDIO
- Talking-head templates: voice only, optional instrumental bed (no vocals) 8-10 dB under the voice (T1/T2b, as measured), ducked
  under speech; T2a measured louder (bed only 1-3 dB under speech) - confirm by ear before copying. T4: no bed.
- T3/T5/T6: licensed/trending song is the main audio (from IG's library, added at upload); voice optional.
- No sound effects were heard/seen as a pattern (not verified by listening; see open items).

CHOOSE THE TEMPLATE
- Education with 3-5 points and a free-training CTA -> T1 (branded) or T3 (reach).
- Legal how-to from the office set -> T2a (best performer with speech) or T2b.
- Faith / mindset / story -> T4 (raw) or T5 (story in boxes).
- Lifestyle, outfits, reactions, celebrations -> T6 with a trending song.
```

---

## 11. Reference frames (`assets/style-frames/`)

| File | Shows |
|---|---|
| F01 `01-motion-hook-counter-blackbox.jpg` | T1 hook: counter + black serif box + karaoke caption |
| F02 `02-motion-credential-card.jpg` | T1 credential card "20+ YEARS AS AN ATTORNEY" |
| F03 `03-motion-title-being-bankable.jpg` | T1 concept title "THE DIFFERENCE / being BANKABLE" |
| F04 `04-motion-3-things-slate.jpg` | T1 "3 THINGS 01 02 03" slate + gold keyword caption |
| F05 `05-motion-section-chip-checklist.jpg` | T1 section chip "01 CONSISTENT ADDRESS" + checklist tiles |
| F06 `06-motion-unbankable-stamp.jpg` | T1 pink "UNBANKABLE" stamp |
| F07 `07-motion-bank-statement-mock.jpg` | T1 mock bank statement with PERSONAL tags |
| F08 `08-motion-risk-gauge.jpg` | T1 "RISK TO THE BANK" gauge card |
| F09 `09-studio-hook-titlebox.jpg` | T2 office set + black serif hook box |
| F10 `10-studio-caption-purple-highlight.jpg` | T2a caption: yellow on purple keyword box |
| F11 `11-studio-hook-mint-box.jpg` | T2 mint hook box |
| F12 `12-studio-hook-white-box.jpg` | T2 white hook box |
| F13 `13-studio-kinetic-type.jpg` | T2b kinetic word |
| F14 `14-studio-pip-broll-kinetic.jpg` | T2b PiP image + metallic italic keyword |
| F15 `15-dance-list-hook.jpg` | T3 hook box over dance |
| F16 `16-dance-list-item.jpg` | T3 numbered tip box |
| F17 `17-dance-mint-list-hook.jpg` | T3 mint boxes (grants) |
| F18 `18-selfie-faith-hook-pills.jpg` | T4 two white pills hook, mirrored selfie |
| F19 `19-story-text-hook.jpg` | T5 story text box |
| F20 `20-story-comment-bank-cta.jpg` | T5 Comment "BANK" pill |
| F21 `21-promo-serif-captions.jpg` | T7 promo selfie serif captions (native 1080×1920) |
| F22 `22-lifestyle-pov-top-box.jpg` | T6 POV text box at top |
| F23 `23-ai-cinematic-subtitle.jpg` | AI book series subtitle (not to copy) |
| F24 `24-motion-pink-keyword-caption.jpg` | T1 pink active-word caption |

---

## 12. Limits of this analysis (read before relying on it)

- Fonts are **closest Google matches** judged by eye, not identified from project files. Hex colours are medians of
  frame pixels after Instagram's compression (±5–10 per channel).
- Sizes/positions are measured on 720×1280 delivery files and scaled ×1.5.
- Zoom % is a visual estimate. Music bed level is measured from the audio between words (section 7), not by ear;
  sound effects were not checked by listening.
- 16 of 98 reels were checked frame by frame; the other 82 only by cover image + metadata. Two chosen reels
  (DgbjsWWRz0g, Df2H0q0RhMY) could not be downloaded (CDN host did not resolve).
- Template play medians use small samples; T5/T6 numbers come from hand-picked hits.
- DfdvOZGxsmV and DgvUUI1xHQE downloaded as video-only files (Instagram serves their audio separately), so they have no
  transcript; their pacing comes from frames only.
- Word timestamps for the 14 transcribed reels: `data/ig-reels-transcripts-2026-12-11.json` (whisper `small`, may mis-hear
  song lyrics).

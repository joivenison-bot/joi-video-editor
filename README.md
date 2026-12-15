# Joi Video Editor (v2)

Automatic reel editor for Joi Hunt (@joihunt_esq). It runs inside the Claude Code cloud routine
**"Joi Video Editor"**. The routine only runs commands; all editing is deterministic Python + ffmpeg.
Style source: `EDITING.md` (copy of `content-engine/14-EDITING.md`, section 10 = the spec this code implements).

```
python edit.py --job job.json --in raw.mp4 --out out/        # edit (about 1-3 min for a 60 s clip)
python ghl_upload.py --job job.json --out out/               # upload to HighLevel + create the post
python ghl_upload.py --job job.json --out out/ --dry-run     # show the requests, send nothing
```

## What edit.py does
1. **Transcribe** (`transcribe.py`): faster-whisper with word timestamps, int8 on CPU. Model chain small → base → tiny.
   For each model it tries `MODEL_DIR` / `./models` first, then the Hugging Face cache, then a download (2 tries each).
   If no model works it uses **script alignment**: the job's `script` / `scriptBeats` text is spread over the speech parts
   found by ffmpeg `silencedetect`, so captions always appear. If there's no script either, mode = `none` (no captions).
   The mode used is written to `result.json` (`captions_mode`).
2. **Cut** (`cut.py`): trims before the first word, removes pauses > 0.35 s (keeps 0.10 s padding), drops `um`/`uh`
   (and `like` only when it stands alone), removes immediate repeats (false starts such as "you need to you need to"),
   and ends 1.2 s after the last word. Cuts snap to the 30 fps frame grid, so audio stays in sync.
3. **Graphics** (`graphics.py`, one ASS file + emoji PNG overlays):
   - Hook box from frame 0 to 3.3 s with `hookText`: Style A (T1: black box, white Source Serif 4 58 px, y=1240) or
     Style B (T2a: white pill, Montserrat ExtraBold 50 px, y=1160). Emoji in the hook text are drawn as Twemoji images.
   - **T1 captions**: 2–3 words, Montserrat ExtraBold 78 px caps, `#F8FCFE` with a soft shadow; the active word is
     gold `#E1CB68` (pink `#D9137E` on numbers, negatives and key words) and pops 90 → 100 % in 80 ms; centre y=1500.
   - **T2a captions**: 2 lines × 2–4 words, Montserrat Black 64 px, black drop shadow; one keyword per group turns
     yellow `#FCEE00` on a purple `#943CD2` box when she says it; centre y=1230.
   - Captions move below the hook box while both are on screen.
   - **T1 section chips** "01 / 02 / 03" at y=190 when each numbered script beat starts (beat text matched to the
     transcript), with progress dots (pink = current). A **"3 THINGS 01 02 03" slate** appears just before point 1.
   - **Pink stamp** (`#EA0B87`, -8°, 140 → 100 % in 120 ms) on punch words: denied, unbankable, never, rejected, declined, broke.
   - **Emoji pops** above the spoken word for 0.8 s (money 💰, bank 🏦, LLC/business 🏢, credit 💳, approved ✅,
     no/stop/denied 🚫, mistake/risk ⚠️, grow 📈, contract 📄, law/attorney ⚖️, funding 💵, tax 🧾, address 🏠, debt 📉,
     community 🤝 …; at most one every 2.2 s).
   - Optional T1 counter ("YOUR BUSINESS MAKES $66,000+ → $100,000+") when the job has `counter`.
   - Swear words are masked in captions (F*CK, SH*T).
4. **Framing** (`render.py`): vertical video → fill 1080×1920, centred on the face (OpenCV). Landscape with a big face
   → 9:16 crop on the face. Landscape without a big face (screen share) → whole frame over a blurred background.
   **T1 zoom**: 1.00 / 1.18 on every 2nd cut (long takes get a punch-in every ~3 s), anchored on the face.
5. **Render**: 1080×1920, 30 fps, H.264 High (CRF 20), AAC 48 kHz, 2-pass loudnorm to -14 LUFS / -1 dBTP.
   Outputs: `edited.mp4`, `edited_24mb.mp4` (2-pass, ≤ 24 MB for HighLevel's 25 MB file limit), `cover.jpg`
   (frame with the hook), `transcript.json`, `result.json`.

## Job fields used
`template` (T1 default, T2a), `hookText`, `scriptBeats` (strings `BEAT 2 — say: "…" | on-screen text: "NUMBER 01 — …"`
or objects `{say, onScreen}`), `script` (optional full text), `counter` (optional `{label, from, to, prefix, suffix}`),
`hookStyle` (optional A/B/C override), `language` (default en). For ghl_upload.py: `caption`, `hashtags`, `postTimeET`
(`2026-12-14T09:00`, America/New_York), `postMode` (draft | scheduled), `platforms` (["instagram"]), `videoId`,
`ghlUserId` (optional).
Chips appear only where a point is confidently found in the speech (key words of the beat's `say` text, fuzzy-matched;
≥ 55 % weighted coverage, ≥ 2 key words, incl. one word unique to that point). Unmatched points get no chip; if fewer
than 2 match there are no chips and no "3 THINGS" slate. The decision is in result.json: `chips_matched`,
`chips_skipped` (with reason + score), `chips_decision`.
Chips are only considered for beats whose on-screen text is numbered (`NUMBER 01 — LABEL`, `01 — LABEL`), or, without
numbers, for beats 2..n (not the CTA) when there are 2–5 of them.

## result.json (read this after every run)
`ok`, `captions_mode` (whisper | script | none), `speech_model`, `duration_in/out`, `max_word_gap`, `dropped_words`,
`framing`, `graphics` (hook style, chips with times, stamps, emoji), `edited` / `edited_24mb` (path, bytes),
`loudness_lufs`, `steps` (each step ok + seconds), `notes`, and on failure `failed_step` + `error`.

## ghl_upload.py
REST API v2 (`Version: 2021-07-28`), location `60bE92irzl7OdsOALlIJ`:
upload `edited.mp4` if ≤ 25 MB, else `edited_24mb.mp4` → `POST /medias/upload-file`; cover.jpg as the thumbnail;
`GET /social-media-posting/{loc}/accounts` (platforms from the job, not expired); `GET /users/?locationId=` if no user id;
`POST /social-media-posting/{loc}/posts` with `type` reel, `status` draft/scheduled, `scheduleDate` UTC ISO.
Auth: `GHL_TOKEN` env, or (when unset) no header so the cloud network secret injects it. Writes `out/ghl_result.json`
(`postId`, `editedUrl`, `scheduledFor`); won't post twice for the same out folder unless `--force`.
If REST fails it prints how to do the same with the HighLevel connector and `edited_24mb.mp4`.

## Environment variables
| Var | Default | Use |
|---|---|---|
| `MODEL_DIR` | `./models` | where whisper models are looked for / downloaded |
| `WHISPER_MODELS` | `small,base,tiny` | model chain |
| `NO_DOWNLOAD` | unset | `1` = never download a model |
| `FFMPEG` | auto | ffmpeg binary (must have libass); else system ffmpeg, else imageio-ffmpeg |
| `X264_PRESET` | `medium` | speed/size trade-off |
| `GHL_TOKEN` / `GHL_USER_ID` / `GHL_LOCATION_ID` / `GHL_POST_TYPE` | – / lookup / Joi's / `reel` | ghl_upload.py |

## Setup (cloud environment)
`bash setup.sh`: apt ffmpeg + fontconfig, `pip install -r requirements.txt`, registers fonts, pre-downloads whisper
`base` into `./models` (3 tries), then renders a 6 s self-test. Each part prints `SETUP OK` or `SETUP ERROR`.
Network allowlist for the environment: `services.leadconnectorhq.com`, `huggingface.co`, `*.huggingface.co`,
`cdn-lfs.huggingface.co`, `*.hf.co`, `cas-bridge.xethub.hf.co`, `*.xethub.hf.co`, `github.com`,
`raw.githubusercontent.com` (+ the default package managers: pypi.org, files.pythonhosted.org, Ubuntu apt mirrors).
If Hugging Face is blocked: commit `models/faster-whisper-tiny/` (~75 MB) to the repo, or accept script-alignment captions.

## Files
`edit.py` (entry) · `transcribe.py` · `cut.py` · `graphics.py` · `render.py` · `common.py` · `ghl_upload.py` ·
`setup.sh` · `requirements.txt` · `fonts/` · `assets/emoji/` · `tests/` (sample jobs).

## Licences
- Fonts (SIL Open Font License 1.1, licence files in `fonts/licenses/`): Montserrat (ExtraBold, Black, SemiBold, Black Italic),
  Source Serif 4 (Regular, Bold), Inter Medium, Playfair Display Italic.
- Emoji: Twemoji graphics by Twitter, Inc. and other contributors (jdecked/twemoji), **CC-BY 4.0**,
  `assets/emoji/LICENSE-TWEMOJI-CC-BY-4.0.txt`. Rendered from SVG to 256 px PNG. Attribution: "Emoji graphics by Twemoji (CC-BY 4.0)".
- faster-whisper (MIT), Whisper models (MIT), ffmpeg (LGPL/GPL builds).

## Known limits
- Not built yet from the style guide: T1 credential card, checklist tiles, mock bank-statement cards, gauge, T2 B-roll,
  T2b kinetic type, T3–T6 templates, music bed. T4 only changes the hook (two white pills, 6 s).
- Face detection is a Haar cascade: big sunglasses or side angles can miss the face (falls back to centre framing).
- Script-alignment captions are approximate and only match if she reads the script close to word for word.
- Keyword → emoji and punch-word lists are fixed lists in `graphics.py` (easy to extend).

## v3 (voice, details, widgets)
- `voice.py`: cleans the whole recording first (denoise, de-ess, EQ, level). Speech-to-text also hears the clean version.
- `cut.py`: uses the voice detector, so pauses hidden inside a stretched word are cut and captions never freeze; retakes are removed.
- `render.py`: gentle automatic light / colour / sharpness correction; soft punch-in on T2.
- `graphics.py`: captions, hook and cards stay under the chin; captions split where they read naturally.
- `widgets.py`: animated cards BEHIND the speaker, only when the speech calls for one. Off for one video: `"widgets": false`
  in the job, or `--widgets off`. `result.json` lists what was shown and why.

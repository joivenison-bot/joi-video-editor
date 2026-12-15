#!/usr/bin/env python3
"""Joi Hunt reel editor: one command does the whole edit.

    python edit.py --job job.json --in raw.mp4 --out out/

Outputs in --out: edited.mp4 (CRF quality), edited_24mb.mp4 (<= 24 MB for the HighLevel file limit),
cover.jpg (frame with the hook text), result.json (mode used, duration, sizes, steps), transcript.json.
Exit code 0 = success, 1 = failed (result.json then holds "error" and "failed_step").
"""
from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import Log, ffmpeg_exe, probe, write_json  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--job", required=True, help="job JSON (app job row: hookText, scriptBeats, template ...)")
    ap.add_argument("--in", dest="src", required=True, help="raw video file")
    ap.add_argument("--out", required=True, help="output folder")
    ap.add_argument("--template", help="override job.template (T1 | T2a)")
    ap.add_argument("--captions-mode", default="auto", choices=["auto", "whisper", "script", "none"],
                    help="auto = whisper, else script alignment, else none")
    ap.add_argument("--transcript", help="reuse a transcript.json from an earlier run (skips speech-to-text)")
    ap.add_argument("--crf", type=int, default=20)
    ap.add_argument("--preset", default=None, help="x264 preset (default medium, env X264_PRESET)")
    ap.add_argument("--no-small", action="store_true", help="skip edited_24mb.mp4")
    ap.add_argument("--broll", help="optional b-roll JSON {clips:[{file, keywords}]} (see broll.py)")
    ap.add_argument("--widgets", default="auto", choices=["auto", "off"],
                    help="auto = cards behind the speaker where the speech calls for them (see widgets.py)")
    args = ap.parse_args(argv)

    args.src = str(Path(args.src).resolve())  # ffmpeg runs inside out/work, so never pass a relative path
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    work = out / "work"
    work.mkdir(exist_ok=True)
    log = Log()
    result = {"ok": False, "input": str(args.src)}
    step = "start"
    try:
        step = "read job"
        with log.step(step):
            job = json.loads(Path(args.job).read_text(encoding="utf-8"))
            if isinstance(job.get("job"), dict):  # tolerate {"job": {...}}
                job = job["job"]
            template = (args.template or job.get("template") or "T1").strip()
            if template.upper() not in ("T1", "T2", "T2A", "T4"):
                log.note(f"template {template} not built yet, using T1")
                template = "T1"
            result.update({"videoId": job.get("videoId"), "template": template})

        step = "probe"
        with log.step(step):
            log(f"ffmpeg: {ffmpeg_exe()}")
            info = probe(args.src)
            log(f"input {info['width']}x{info['height']} {info['fps']}fps {info['duration']:.1f}s "
                f"audio={info['has_audio']} rot={info['rotation']}")
            result["input_info"] = info
            if info["duration"] < 1:
                raise RuntimeError("input video is shorter than 1 second")

        voice_wav, silences = None, []
        if info["has_audio"]:
            step = "voice clean-up"
            with log.step(step):
                import voice
                from common import ffmpeg
                rawwav, voice_wav = work / "voice_raw.wav", work / "voice.wav"
                ffmpeg(["-i", args.src, "-vn", "-ac", "2", "-ar", "48000", "-af", "aresample=async=1:first_pts=0",
                        "-c:a", "pcm_s16le", rawwav])
                vinfo = voice.clean(rawwav, voice_wav, work, log)
                silences = vinfo.pop("silences", [])
                result["voice"] = vinfo
                log(f"voice: {vinfo}")

        step = "transcribe"
        with log.step(step):
            from transcribe import transcribe
            mode = "none" if not info["has_audio"] and args.captions_mode == "auto" else args.captions_mode
            if args.transcript and Path(args.transcript).exists():
                tr = json.loads(Path(args.transcript).read_text(encoding="utf-8"))
                log(f"reusing transcript {args.transcript}")
            else:
                tr = transcribe(voice_wav or args.src, job, work, info["duration"], log, force_mode=mode)
            write_json(out / "transcript.json", tr)
            result["captions_mode"] = tr["mode"]
            result["speech_model"] = tr.get("model")
            if tr["mode"] != "whisper":
                log.note(f"captions mode = {tr['mode']} ({tr.get('reason', '')})")
            log(f"{len(tr['words'])} words, mode {tr['mode']}")

        step = "cut plan"
        with log.step(step):
            from cut import plan_cuts
            plan = plan_cuts(tr["words"], info["duration"], template,
                             silences=silences if tr["mode"] == "whisper" else [])
            write_json(work / "cut_plan.json", {k: v for k, v in plan.items()})
            log(f"{len(plan['segments'])} segments, {len(plan['shots'])} shots, "
                f"{info['duration']:.1f}s -> {plan['out_duration']:.1f}s, max gap {plan['max_gap']}s, "
                f"dropped {plan['dropped']}")
            result.update({"segments": len(plan["segments"]), "shots": len(plan["shots"]),
                           "duration_in": round(info["duration"], 2), "duration_out": plan["out_duration"],
                           "max_word_gap": plan["max_gap"], "dropped_words": plan["dropped"]})

        step = "framing"
        with log.step(step):
            import render
            framing = render.analyse_framing(args.src, info, work, log)
            result["framing"] = {"mode": framing["mode"], "face": framing["face"]}
            framing["look"] = render.analyse_look(work, info, log)
            face = render.face_box_out(info, framing)
            result["framing"]["look"] = framing["look"]
            log(f"framing {framing['mode']} face={framing['face']}")

        broll = []
        if args.broll:
            step = "b-roll plan"
            with log.step(step):
                try:
                    import broll as brollmod
                    broll = brollmod.plan(args.broll, plan["words"], plan["out_duration"], log)
                except Exception as e:  # noqa: BLE001 - b-roll is optional, never block the reel
                    log.note(f"b-roll: plan failed ({type(e).__name__}: {e}), no b-roll")
                    broll = []
                result["broll"] = broll
                log(f"b-roll: {len(broll)} clip(s) " + ", ".join(f"{b['start']:.1f}s {b['how']} {b['keyword']}"
                                                         for b in broll))

        scenes = []
        if args.widgets == "auto" and tr["mode"] == "whisper" and framing["mode"] == "cover":
            step = "widgets"
            with log.step(step):
                try:
                    import widgets
                    planned = widgets.plan(job, plan["words"], plan["out_duration"], template, log,
                                           busy=[(b["start"] - 0.5, b["end"] + 0.5) for b in broll])
                    scenes = widgets.make_scenes(args.src, info, plan, framing, planned, face, template, work, log)
                except Exception as e:  # noqa: BLE001 - widgets are optional, never block the reel
                    log.note(f"widgets: failed ({type(e).__name__}: {e}), none shown")
                    scenes = []
        result["widgets"] = [{k: s[k] for k in ("kind", "start", "end", "why")} for s in scenes]

        step = "graphics"
        with log.step(step):
            import graphics
            gfx = graphics.build(job, plan["words"], plan["out_duration"], template, work / "graphics.ass",
                                 face=face, scenes=scenes)
            overlays = gfx.pop("overlays")
            result["graphics"] = gfx
            result["chips_matched"] = gfx["chips_matched"]
            result["chips_skipped"] = gfx["chips_skipped"]
            result["chips_decision"] = gfx["chips_decision"]
            if gfx["chips_skipped"]:
                log.note(f"chips: {gfx['chips_decision']}; skipped "
                         + ", ".join(f"{c['n']:02d} {c['label']} ({c['reason']}, score {c['score']})"
                                     for c in gfx["chips_skipped"]))
            log(f"hook style {gfx['hook_style']}, {gfx['caption_groups']} caption groups, "
                f"{len(gfx['chips'])} chips, {gfx['stamps']} stamps, {len(gfx['emoji'])} emoji pops")

        step = "audio"
        with log.step(step):
            audio = render.render_audio(voice_wav or args.src, info, plan["segments"], plan["out_duration"], work, log)

        step = "render edited.mp4"
        with log.step(step):
            edited = out / "edited.mp4"
            try:
                render.render_video(args.src, info, plan, framing, work / "graphics.ass", overlays, audio, edited,
                                    work, log, crf=args.crf, preset=args.preset, broll=broll, scenes=scenes)
            except Exception as e:  # noqa: BLE001
                if not broll and not scenes:
                    raise
                log.note(f"render with b-roll / widgets failed ({type(e).__name__}), rendering without them")
                result["broll"], result["widgets"] = [], []
                render.render_video(args.src, info, plan, framing, work / "graphics.ass", overlays, audio, edited,
                                    work, log, crf=args.crf, preset=args.preset)
            o = probe(edited)
            result["edited"] = {"path": str(edited), "bytes": edited.stat().st_size,
                                "duration": round(o["duration"], 2), "size": f"{o['width']}x{o['height']}"}
            lufs = render.measure_lufs(edited)
            result["loudness_lufs"] = lufs
            log(f"edited.mp4 {edited.stat().st_size / 1e6:.1f} MB, {o['duration']:.1f}s, {lufs} LUFS")

        step = "cover.jpg"
        with log.step(step):
            render.make_cover(edited, out / "cover.jpg", t=min(1.0, plan["out_duration"] / 3))
            result["cover"] = str(out / "cover.jpg")

        if not args.no_small:
            step = "edited_24mb.mp4"
            with log.step(step):
                small = render.make_small(edited, out / "edited_24mb.mp4", plan["out_duration"], work, log)
                result["edited_24mb"] = {"path": str(out / "edited_24mb.mp4"), **small}
                log(f"edited_24mb.mp4 {small['bytes'] / 1e6:.1f} MB ({small['method']})")
        result["ok"] = True
    except Exception as e:
        traceback.print_exc()
        result.update({"ok": False, "failed_step": step, "error": f"{type(e).__name__}: {str(e)[:1500]}"})
    result["steps"] = log.steps
    result["notes"] = log.notes
    write_json(out / "result.json", result)
    log(f"result.json written: ok={result['ok']}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

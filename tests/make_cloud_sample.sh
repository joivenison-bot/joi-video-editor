#!/usr/bin/env bash
# Neutral test clip (no customer footage): NASA portrait (public domain) + whisper's speech sample. Usage: bash tests/make_cloud_sample.sh DIR
set -e; D=$1; mkdir -p "$D"
curl -sSfL -o "$D/p.png" https://raw.githubusercontent.com/scikit-image/scikit-image/v0.22.0/skimage/data/astronaut.png
curl -sSfL -o "$D/a.flac" https://raw.githubusercontent.com/openai/whisper/main/tests/jfk.flac
ffmpeg -hide_banner -loglevel error -y -loop 1 -framerate 30 -i "$D/p.png" -stream_loop 2 -i "$D/a.flac" -t 30 -vf "crop=270:480:95:0,scale=720:1280,format=yuv420p" \
  -c:v libx264 -preset veryfast -c:a aac -ar 48000 "$D/raw.mp4"
python3 - "$D" <<'P'
import json, sys
d = sys.argv[1]
json.dump({"videoId": "sample", "template": "T2a", "hookText": "IS YOUR LLC REALLY SET UP? ✅", "scriptBeats": []}, open(d + "/job.json", "w"))
txt = ("Is your business really set up the right way or not. You filed the LLC, you got the EIN, but no operating agreement. "
       "Now listen to me. I have 20+ years as an attorney and I see this every week. Then you apply and you get denied. "
       "So stop mixing business money and personal money. Put it in writing now and come see me at the bank okay.")
t, w = .2, []
for x in txt.split():
    w.append({"w": x, "s": round(t, 2), "e": round(t + .3, 2), "p": .9}); t += .4
json.dump({"mode": "whisper", "model": "sample", "words": w}, open(d + "/tr.json", "w"))
P

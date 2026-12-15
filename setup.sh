#!/usr/bin/env bash
# Setup for the "Joi Video Editor" cloud environment (Claude Code on the web) or any Ubuntu/Debian box.
# Safe to re-run. Prints a clear OK / ERROR line for each part.
set -u
cd "$(dirname "$0")"
ok()   { echo "SETUP OK:    $*"; }
err()  { echo "SETUP ERROR: $*" >&2; }
SUDO=""; [ "$(id -u)" != "0" ] && command -v sudo >/dev/null && SUDO="sudo -n"

# 1. ffmpeg + fontconfig (apt). If apt is not possible, pip's imageio-ffmpeg binary is used instead.
if command -v apt-get >/dev/null; then
  if $SUDO apt-get update -qq && $SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq ffmpeg fontconfig >/dev/null; then
    ok "apt ffmpeg $(ffmpeg -version | head -1 | cut -d' ' -f3)"
  else
    err "apt-get install ffmpeg failed - will fall back to the imageio-ffmpeg binary from pip"
  fi
fi

# 2. Python packages (handles PEP 668 'externally managed' Pythons)
PY=${PYTHON:-python3}
if $PY -m pip install -q -r requirements.txt 2>/tmp/pip.err || \
   $PY -m pip install -q --break-system-packages -r requirements.txt 2>/tmp/pip.err; then
  ok "pip packages installed"
else
  err "pip install failed:"; tail -5 /tmp/pip.err >&2; exit 1
fi

# 3. Fonts: edit.py loads ./fonts directly; also register them system-wide (harmless if it fails)
mkdir -p ~/.fonts && cp fonts/*.ttf ~/.fonts/ 2>/dev/null && (fc-cache -f >/dev/null 2>&1 || true)
ok "fonts: $(ls fonts/*.ttf | wc -l) files"

# 4. Pre-download the whisper models ('base' = safety net, 'small' = better words) into ./models (3 tries; 2nd/3rd try without Xet storage)
for i in 1 2 3; do
  if [ $i -gt 1 ]; then export HF_HUB_DISABLE_XET=1; sleep $((i*5)); fi
  if $PY -c "from faster_whisper import WhisperModel; WhisperModel('base', device='cpu', compute_type='int8', download_root='models')" 2>/tmp/whisper.err; then
    ok "whisper model 'base' ready in ./models (try $i)"; MODEL_OK=1; break
  fi
  err "whisper model download try $i failed: $(tail -1 /tmp/whisper.err)"
done
$PY -c "from faster_whisper import WhisperModel; WhisperModel('small', device='cpu', compute_type='int8', download_root='models')" 2>/tmp/whisper.err \
  && ok "whisper model 'small' ready in ./models" || echo "SETUP NOTE:  whisper 'small' not downloaded, 'base' will be used"
[ "${MODEL_OK:-0}" = "1" ] || err "NO speech model: captions will use script alignment (allow huggingface.co, *.hf.co, *.xethub.hf.co in the environment's network settings)"

# 5. Self-test: 4 s synthetic clip through the whole editor (script-alignment captions, no model needed)
mkdir -p out/selftest
FF=$($PY -c "import sys; sys.path.insert(0,'.'); from common import ffmpeg_exe; print(ffmpeg_exe())" 2>/tmp/ff.err) || { err "no usable ffmpeg: $(tail -1 /tmp/ff.err)"; exit 1; }
"$FF" -hide_banner -loglevel error -y -f lavfi -i "testsrc2=s=720x1280:r=30:d=6" -f lavfi -i "sine=f=220:d=6" \
  -shortest -c:v libx264 -pix_fmt yuv420p -c:a aac out/selftest/in.mp4
if $PY edit.py --job tests/job.selftest.json --in out/selftest/in.mp4 --out out/selftest --captions-mode script --preset ultrafast --no-small >/tmp/selftest.log 2>&1; then
  ok "self-test render passed (ffmpeg: $FF)"
else
  err "self-test render FAILED - last lines:"; tail -15 /tmp/selftest.log >&2; exit 1
fi
echo "SETUP DONE"

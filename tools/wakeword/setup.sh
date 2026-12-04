#!/usr/bin/env bash
# One-time setup for wake word training. Safe to rerun: finished parts are skipped.
#
# Everything big lives OUTSIDE the repo in $WAKEWORD_HOME (default ~/wakeword-data):
#   venv/       Python 3.11 environment just for training
#   src/        openWakeWord and piper-sample-generator source code
#   data/       background noise, room echoes, negative features (~20 GB)
#   runs/       one folder per trained model
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WAKEWORD_HOME="${WAKEWORD_HOME:-$HOME/wakeword-data}"
VENV="$WAKEWORD_HOME/venv"
SRC="$WAKEWORD_HOME/src"
DATA="$WAKEWORD_HOME/data"

# Pinned versions of the code we clone. A tag, branch or commit hash.
OWW_REPO="https://github.com/dscripka/openWakeWord"
OWW_REF="${OWW_REF:-v0.6.0}"
# Official v2.0.0: matches the en_US-libritts_r-medium voice below and phonemizes with piper-phonemize.
# (dscripka's older fork wants a different voice file and the espeak_phonemizer library.)
PSG_REPO="https://github.com/rhasspy/piper-sample-generator"
PSG_REF="${PSG_REF:-v2.0.0}"
PIPER_MODEL_URL="https://github.com/rhasspy/piper-sample-generator/releases/download/v2.0.0/en_US-libritts_r-medium.pt"
OWW_MODELS_URL="https://github.com/dscripka/openWakeWord/releases/download/v0.5.1"
TORCH_INDEX="https://download.pytorch.org/whl/cu121"

# torch's CUDA libraries are ~3 GB of wheels from pypi.nvidia.com; uv's default 30 s timeout is too
# short for a slow or busy connection. Override with UV_HTTP_TIMEOUT=... if needed.
export UV_HTTP_TIMEOUT="${UV_HTTP_TIMEOUT:-300}"
export UV_HTTP_RETRIES="${UV_HTTP_RETRIES:-6}"

step() { echo; echo "=== $* ==="; }

mkdir -p "$SRC" "$DATA"

step "1/6 Checks"
command -v uv >/dev/null || { echo "uv not found. Install it: curl -LsSf https://astral.sh/uv/install.sh | sh"; exit 1; }
command -v nvidia-smi >/dev/null || echo "WARNING: nvidia-smi not found; training will run on the CPU (very slow)."
case "$PWD" in /mnt/*) echo "NOTE: you're under /mnt (Windows disk). Fine for running scripts; data still goes to $WAKEWORD_HOME.";; esac

step "2/6 Python 3.11 venv at $VENV"
if [ ! -x "$VENV/bin/python" ]; then
  uv venv --python 3.11 "$VENV"
fi
PY="$VENV/bin/python"
"$PY" --version

step "3/6 Python packages"
# torch must come from PyTorch's own index to get the CUDA build. 2.5.1 because piper-sample-generator
# loads its voice with torch.load, which newer torch (2.6+) refuses by default (weights_only=True).
uv pip install --python "$PY" --index-url "$TORCH_INDEX" torch==2.5.1 torchaudio==2.5.1
uv pip install --python "$PY" -r "$HERE/requirements-train.txt"

step "4/6 Source code (openWakeWord $OWW_REF, piper-sample-generator $PSG_REF)"
clone() {  # clone <url> <dir> <ref>
  if [ ! -d "$2/.git" ]; then git clone "$1" "$2"; fi
  git -C "$2" remote set-url origin "$1"   # in case the source moved (it did once: fork -> official)
  git -C "$2" fetch --tags --quiet
  git -C "$2" checkout --quiet "$3"
  echo "$(basename "$2"): $(git -C "$2" rev-parse --short HEAD)"
}
clone "$OWW_REPO" "$SRC/openwakeword" "$OWW_REF"
clone "$PSG_REPO" "$SRC/piper-sample-generator" "$PSG_REF"
# --no-deps: its declared deps include tflite-runtime, which training doesn't need; the real ones are pinned above.
uv pip install --python "$PY" --no-deps -e "$SRC/openwakeword"

step "5/6 Model files"
fetch() {  # fetch <url> <file>: download once, resume if interrupted
  if [ -s "$2" ] && [ ! -f "$2.part" ]; then echo "have $(basename "$2")"; return; fi
  mkdir -p "$(dirname "$2")"
  touch "$2.part"
  wget -c -q --show-progress -O "$2" "$1"
  rm -f "$2.part"
}
fetch "$PIPER_MODEL_URL" "$SRC/piper-sample-generator/models/en_US-libritts_r-medium.pt"
for m in melspectrogram.onnx embedding_model.onnx; do
  fetch "$OWW_MODELS_URL/$m" "$SRC/openwakeword/openwakeword/resources/models/$m"
done

step "6/6 Training data (the big part; resumes if interrupted)"
HF="https://huggingface.co/datasets/davidscripka/openwakeword_features/resolve/main"
fetch "$HF/validation_set_features.npy" "$DATA/validation_set_features.npy"
fetch "$HF/openwakeword_features_ACAV100M_2000_hrs_16bit.npy" "$DATA/openwakeword_features_ACAV100M_2000_hrs_16bit.npy"
"$PY" "$HERE/prepare_data.py" "$DATA"

step "GPU check"
"$PY" -c "import torch; print('torch', torch.__version__, '| CUDA:', torch.cuda.is_available(), '|', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'no GPU')"

{
  echo "openwakeword $(git -C "$SRC/openwakeword" rev-parse HEAD)"
  echo "piper-sample-generator $(git -C "$SRC/piper-sample-generator" rev-parse HEAD)"
  uv pip freeze --python "$PY"
} > "$WAKEWORD_HOME/versions.txt"
echo
echo "Setup done. Exact versions saved to $WAKEWORD_HOME/versions.txt"
echo "Next: tools/wakeword/train.sh --quick   (pipeline check), then tools/wakeword/train.sh"

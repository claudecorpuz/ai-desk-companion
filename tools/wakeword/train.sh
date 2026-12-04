#!/usr/bin/env bash
# Train the wake word in wakeword.yaml. Run setup.sh once first.
#
#   tools/wakeword/train.sh                 full run (hours)
#   tools/wakeword/train.sh --quick         tiny run to check everything works (minutes; model not usable)
#   tools/wakeword/train.sh --from augment  restart at a later step: generate | augment | train
#   tools/wakeword/train.sh --fresh         move the old run aside first (needed after changing the
#                                           phrase, voices or speeds: old clips would be reused)
#
# The three steps are openWakeWord's own: generate synthetic clips -> augment (add noise and room
# echo, turn into features) -> train the small model. Each step's output is kept, so a crash in
# step 3 doesn't redo steps 1-2.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
WAKEWORD_HOME="${WAKEWORD_HOME:-$HOME/wakeword-data}"
PY="$WAKEWORD_HOME/venv/bin/python"
TRAIN_PY="$WAKEWORD_HOME/src/openwakeword/openwakeword/train.py"

QUICK=""
FROM="generate"
FRESH=""
while [ $# -gt 0 ]; do
  case "$1" in
    --quick) QUICK="--quick" ;;
    --from) FROM="$2"; shift ;;
    --fresh) FRESH=1 ;;
    *) echo "unknown option: $1"; exit 1 ;;
  esac
  shift
done

[ -x "$PY" ] || { echo "Run tools/wakeword/setup.sh first."; exit 1; }

CONFIG="$WAKEWORD_HOME/runs/config${QUICK:+-quick}.yaml"
RUN_DIR="$("$PY" "$HERE/make_config.py" "$HERE/wakeword.yaml" "$WAKEWORD_HOME" "$CONFIG" $QUICK)"
NAME="$(basename "$RUN_DIR")"
if [ -n "$FRESH" ] && [ -d "$RUN_DIR" ]; then
  OLD="$RUN_DIR-$(date +%Y%m%d-%H%M)"
  mv "$RUN_DIR" "$OLD"
  echo "Old run moved to $OLD (delete it when the new model is better)"
fi
mkdir -p "$RUN_DIR"
LOG="$RUN_DIR/train.log"
echo "Model: $NAME   config: $CONFIG   log: $LOG"

# Speaking speeds and voice variation from wakeword.yaml (openWakeWord hard-codes them)
"$PY" "$HERE/patch_train.py" "$HERE/wakeword.yaml" "$WAKEWORD_HOME/src/openwakeword"

run() {  # run <flag> <title>
  echo; echo "=== $2 ($(date +%H:%M)) ==="
  "$PY" "$TRAIN_PY" --training_config "$CONFIG" "$1" 2>&1 | tee -a "$LOG"
}

started=""
for s in generate augment train; do
  [ "$s" = "$FROM" ] && started=1
  [ -n "$started" ] || continue
  case "$s" in
    generate) run --generate_clips "1/3 Generate synthetic clips (GPU)" ;;
    augment)
      # openWakeWord skips this step if a feature file exists, even a half-written one from a
      # crash. We only get here when augmenting is wanted, so start clean.
      rm -f "$RUN_DIR/$NAME"/*_features_*.npy
      # Real recordings join the synthetic ones here, after generating (so they don't count
      # towards n_samples) and before augmenting (so they get noise and echo too).
      [ -n "$QUICK" ] || "$PY" "$HERE/add_real_clips.py" "$HERE/wakeword.yaml" "$REPO" "$RUN_DIR/$NAME/positive_train"
      run --augment_clips  "2/3 Augment clips and compute features" ;;
    train)
      # train.py saves the .onnx and then tries to convert it to .tflite, which needs TensorFlow.
      # We only use .onnx on the Pi, so a failure in that last conversion is fine.
      run --train_model "3/3 Train" || true ;;
  esac
done
[ -n "$started" ] || { echo "--from must be generate, augment or train"; exit 1; }

ONNX="$RUN_DIR/$NAME.onnx"
[ -f "$ONNX" ] || { echo; echo "No $ONNX: training failed. See $LOG"; exit 1; }
mkdir -p "$REPO/data/wakeword"
cp "$ONNX" "$REPO/data/wakeword/"
echo
echo "Done: $REPO/data/wakeword/$NAME.onnx"
echo "Copy to Windows:  cp $REPO/data/wakeword/$NAME.onnx /mnt/c/ClaudeAIRobotProject/data/wakeword/"

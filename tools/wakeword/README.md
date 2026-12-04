# Training a custom wake word

Trains an openWakeWord model (e.g. `hey_july.onnx`) on a Linux PC with an NVIDIA GPU. On Windows, use
WSL2 Ubuntu. Nothing here runs on the Pi; the Pi only loads the finished `.onnx` file.

## How it works
openWakeWord doesn't need recordings of your voice. It:
1. **Generates** thousands of synthetic clips of the phrase with Piper (a TTS model with ~900 voices),
   plus sound-alike phrases that must *not* wake it.
2. **Augments** them: mixes in background noise and music, adds room echo, and turns each clip into
   features with openWakeWord's shared embedding model.
3. **Trains** a tiny classifier on those features against ~2,000 hours of pre-computed "not the wake
   word" features (ACAV100M), and exports `<model_name>.onnx`.

## One-time setup (WSL2)
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh      # uv: manages Python 3.11 for us
git clone https://github.com/claudecorpuz/ai-desk-companion ~/ai-desk-companion
cd ~/ai-desk-companion
bash tools/wakeword/setup.sh                          # ~20 GB download; rerun to resume
```
Data, venv and source code go to `~/wakeword-data` (change with `WAKEWORD_HOME=...`), outside the repo.
Keep it in the Linux home (`~`), not under `/mnt/c`, which is slow for many small files.

## Train
Edit `wakeword.yaml` (phrase, model name, sizes), then:
```bash
bash tools/wakeword/train.sh --quick      # minutes: proves the pipeline works; model not usable
bash tools/wakeword/train.sh              # hours: the real model
bash tools/wakeword/train.sh --from train # restart at a step (generate | augment | train)
```
The result is copied to `data/wakeword/<model_name>.onnx`. Then test it with
`python -m companion.ears.wake_test score data/wakeword/<model_name>.onnx` and set `wake.model` in `config.yaml`.

## If it misses a real voice
Our first `hey_july` (Dec 2026) scored 0.9 on its synthetic voices but missed 16 of 20 real "hey July"s:
the synthetic voices only said it quickly (~0.7-1.1 s), and sped-up recordings of the real voice were
recognised. Two fixes, both in `wakeword.yaml`:
- **Slower and more varied voices:** `length_scales` and `noise_scales` (applied to openWakeWord's
  `train.py` by `patch_train.py` on every run; the clone itself stays pinned).
- **Real recordings:** record ~50 clips of the owner on the robot itself, kept apart from the test clips:
  ```bash
  python -m companion.ears.wake_test record yes 50 --train    # on the Pi -> data/wake-train/
  ```
  Copy `data/wake-train/` into this repo's `data/` in WSL. `add_real_clips.py` trims each clip and adds
  `real_clips.copies` copies to the training clips before augmenting. This tunes the model to that
  voice: a friend's copy records its own.

After changing the phrase, voices or speeds, start clean so old clips aren't reused:
`bash tools/wakeword/train.sh --fresh`. Then score the **same** test clips again to compare.

## Why these versions
- **Python 3.11:** piper-phonemize has no wheels for 3.13+ (this is what broke Colab).
- **torch 2.5.1:** piper-sample-generator loads its voice with `torch.load`; torch 2.6+ refuses that by default.
- **numpy 1.26 and the older audio libraries:** match openWakeWord's own training notebook.
- `~/wakeword-data/versions.txt` records the exact versions and commits of each setup run.

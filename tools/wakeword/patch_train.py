"""Set the speaking speeds and voice variation openWakeWord uses for its synthetic clips.

Usage: python patch_train.py <wakeword.yaml> <openwakeword source dir>

openWakeWord v0.6.0 hard-codes them in train.py (length_scales=[0.75, 1.0, 1.25]: Piper's speed,
1.0 = normal, higher = slower). Our first model only ever heard "hey July" said in ~0.7-1.1 s and
missed a real person saying it more slowly (Dec 2026 test). So we let wakeword.yaml choose.

Always starts from the pristine file in git, so running it again (or with new values) is safe.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import yaml

TRAIN_PY = "openwakeword/train.py"


def patch(text: str, length_scales: list[float], noise_scales: list[float]) -> str:
    # All four generate_samples calls (positive/negative x train/validation) get the speeds.
    text, n = re.subn(r"length_scales=\[[^\]]*\]", f"length_scales={length_scales}", text)
    if n != 4:
        raise SystemExit(f"Expected 4 length_scales in {TRAIN_PY}, found {n}: has openWakeWord changed?")
    # Only the two training calls (0.98) get extra voice variation; validation (1.0) stays as is.
    old = "noise_scales=[0.98], noise_scale_ws=[0.98]"
    if text.count(old) != 2:
        raise SystemExit(f"Expected 2 x '{old}' in {TRAIN_PY}: has openWakeWord changed?")
    return text.replace(old, f"noise_scales={noise_scales}, noise_scale_ws={noise_scales}")


def main() -> None:
    ours = yaml.safe_load(Path(sys.argv[1]).read_text())
    src = Path(sys.argv[2])
    pristine = subprocess.run(["git", "-C", str(src), "show", f"HEAD:{TRAIN_PY}"],
                              check=True, capture_output=True).stdout.decode()  # bytes: keeps line endings
    lengths = [float(x) for x in ours.get("length_scales", [0.75, 1.0, 1.25])]
    noises = [float(x) for x in ours.get("noise_scales", [0.98])]
    (src / TRAIN_PY).write_bytes(patch(pristine, lengths, noises).encode())
    print(f"train.py: length_scales={lengths}, noise_scales={noises}")


if __name__ == "__main__":
    main()

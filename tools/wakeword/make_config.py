"""Build openWakeWord's training config from our small wakeword.yaml.

Usage: python make_config.py <wakeword.yaml> <wakeword_home> <out.yaml> [--quick]

Starts from openWakeWord's own example (examples/custom_model.yml in the pinned version), so any
setting we don't mention keeps the value its authors chose, then overrides what's ours: the phrase,
sizes and absolute paths to the data that setup.sh downloaded. Prints the run folder.
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml


def main() -> None:
    ours_path, home, out = Path(sys.argv[1]), Path(sys.argv[2]).expanduser().resolve(), Path(sys.argv[3])
    quick = "--quick" in sys.argv[4:]

    ours = yaml.safe_load(ours_path.read_text())
    sizes = {k: ours[k] for k in ("n_samples", "n_samples_val", "steps")}
    if quick:
        sizes.update(ours["quick"])

    data = home / "data"
    src = home / "src"
    name = ours["model_name"] + ("_quick" if quick else "")
    run_dir = home / "runs" / name

    config = yaml.safe_load((src / "openwakeword" / "examples" / "custom_model.yml").read_text())
    config.update(
        model_name=name,
        target_phrase=[ours["phrase"]],
        custom_negative_phrases=list(ours.get("negative_phrases", [])),
        n_samples=sizes["n_samples"],
        n_samples_val=sizes["n_samples_val"],
        steps=sizes["steps"],
        max_negative_weight=ours["max_negative_weight"],
        target_false_positives_per_hour=ours["target_false_positives_per_hour"],
        tts_batch_size=ours["tts_batch_size"],
        augmentation_batch_size=ours["augmentation_batch_size"],
        piper_sample_generator_path=str(src / "piper-sample-generator"),
        output_dir=str(run_dir),
        rir_paths=[str(data / "mit_rirs")],
        background_paths=[str(data / "audioset_16k"), str(data / "fma")],
        background_paths_duplication_rate=[1, 1],
        false_positive_validation_data_path=str(data / "validation_set_features.npy"),
        feature_data_files={"ACAV100M_sample": str(data / "openwakeword_features_ACAV100M_2000_hrs_16bit.npy")},
    )

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(yaml.safe_dump(config, sort_keys=False))
    print(run_dir)


if __name__ == "__main__":
    main()

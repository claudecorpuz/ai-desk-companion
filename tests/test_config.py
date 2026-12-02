import pytest
from pydantic import ValidationError

from companion.config import load_config


def test_real_config_loads():
    config = load_config()
    assert config.persona.moods[0] == "neutral"
    assert config.persona.file.exists()


def test_typo_in_config_is_rejected(tmp_path):
    bad = tmp_path / "config.yaml"
    bad.write_text(
        "brain:\n  model: x\n  modle: y\n"
        "persona:\n  file: p.md\n  moods: [neutral]\n  langs: [en]\n",
        encoding="utf-8",
    )
    with pytest.raises(ValidationError):
        load_config(bad)


def test_stt_engine_must_be_known():
    from companion.config import SttConfig

    with pytest.raises(ValidationError):
        SttConfig(engine="google")


def test_wake_threshold_must_be_between_0_and_1():
    from companion.config import WakeConfig

    with pytest.raises(ValidationError):
        WakeConfig(threshold=1.5)


def test_tts_speed_is_limited():
    from companion.config import TtsConfig

    with pytest.raises(ValidationError):
        TtsConfig(speed=5)

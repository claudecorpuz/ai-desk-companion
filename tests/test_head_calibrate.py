import pytest

from companion.config import HeadConfig, load_config
from companion.head.calibrate import Calibrator, Cancelled, Result, summary, update_head_yaml
from companion.head.servos import MemoryServos


def run(keys, answers, config=None):
    servos = MemoryServos()
    answers = iter(answers)
    calibrator = Calibrator(servos, iter(keys), ask=lambda q: next(answers), say=lambda t: None)
    return calibrator.run(config or HeadConfig(driver="memory")), servos


def test_walk_through_finds_centre_limits_and_direction():
    keys = (["d", "d", "\r"]            # pan centre 92
            + ["A", "A", "A", "\r"]     # pan low 77
            + ["D", "D", "\r"]          # pan high 102
            + ["a", "\r"]               # tilt centre 89
            + ["A", "\r"]               # tilt low 84
            + ["D", "D", "D", "D", "\r"])  # tilt high 109
    results, servos = run(keys, answers=[True, False])  # pan direction right, tilt wrong way
    assert results["pan"] == Result(92, 77, 102, invert=False)
    assert results["tilt"] == Result(89, 84, 109, invert=True)
    assert servos.pulses == {1: None, 2: None}  # both relaxed at the end


def test_limits_can_never_cross_the_centre_or_leave_0_to_180():
    keys = (["D"] * 30 + ["\r"]       # pan centre: capped at 180
            + ["D", "\r"]             # low can't go above the centre
            + ["\r"]                  # high = centre
            + ["\r", "\r", "\r"])     # tilt all at 90
    results, _ = run(keys, answers=[True, True])
    assert results["pan"].center_deg == 180
    assert results["pan"].min_deg == 180 and results["pan"].max_deg == 180


def test_q_stops_without_results():
    with pytest.raises(Cancelled):
        run(["d", "q"], answers=[])


YAML = """head:
  driver: auto            # comment kept
  pan:                    # turns left-right
    channel: 1
    center_deg: 90        #   straight ahead
    min_deg: 45           #   safe limits
    max_deg: 135
    invert: false         #   direction
  tilt:
    channel: 2
    center_deg: 90
    min_deg: 45
    max_deg: 135
    invert: false
  speed_dps: 90
other:
  pan:
    center_deg: 90
"""


def test_yaml_update_changes_only_the_calibrated_numbers():
    results = {"pan": Result(92.5, 60, 120, False), "tilt": Result(88, 70, 110, True)}
    out = update_head_yaml(YAML, results)
    assert "    center_deg: 92.5        #   straight ahead\n" in out
    assert "    min_deg: 60           #   safe limits\n" in out
    assert "    invert: true\n" in out                    # tilt
    assert "  driver: auto            # comment kept" in out
    assert out.endswith("other:\n  pan:\n    center_deg: 90\n")  # another section: untouched
    assert len(out.splitlines()) == len(YAML.splitlines())


def test_yaml_update_keeps_windows_line_endings():
    text = YAML.replace("\n", "\r\n")
    out = update_head_yaml(text, {"pan": Result(91, 50, 130, False)})
    assert "    center_deg: 91        #   straight ahead\r\n" in out
    assert "\r\n" in out and "\n" not in out.replace("\r\n", "")


def test_the_real_config_yaml_round_trips(tmp_path):
    from pathlib import Path

    text = Path("config.yaml").read_text(encoding="utf-8")
    results = {"pan": Result(93, 50, 140, True), "tilt": Result(85, 60, 120, False)}
    path = tmp_path / "config.yaml"
    path.write_text(update_head_yaml(text, results), encoding="utf-8")
    head = load_config(path).head
    assert (head.pan.center_deg, head.pan.min_deg, head.pan.max_deg, head.pan.invert) == (93, 50, 140, True)
    assert (head.tilt.center_deg, head.tilt.invert) == (85, False)


def test_summary_marks_changes():
    text = summary(HeadConfig(driver="memory"), {"pan": Result(92, 45, 135, False)})
    assert "pan.center_deg" in text and "changed" in text.splitlines()[0]
    assert "changed" not in text.splitlines()[1]


def test_warnings_catch_a_centre_moved_to_a_limit():
    from companion.head.calibrate import Result, warnings
    good = {"pan": Result(92, 50, 135, False), "tilt": Result(88, 60, 120, False)}
    assert warnings(good) == []
    bad = {"pan": Result(45, 45, 134, False), "tilt": Result(0, 0, 33, True)}
    found = warnings(bad)
    assert any(w.startswith("pan: centre 45 is far") for w in found)
    assert any(w.startswith("pan: centre 45 is (almost) at a limit") for w in found)
    assert any(w.startswith("tilt:") for w in found)


def test_roll_mode_asks_about_leaning_not_looking_up():
    questions = []

    def ask(q):
        questions.append(q)
        return True

    calibrator = Calibrator(MemoryServos(), iter(["\r"] * 6), ask=ask, say=lambda t: None)
    calibrator.run(HeadConfig(driver="memory", tilt_mode="roll"))
    assert "lean his head to HIS right" in questions[1]

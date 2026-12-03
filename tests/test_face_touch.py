import pytest
from pydantic import ValidationError

from companion.config import DisplayConfig, TouchConfig
from companion.face.cst816s import ReportReader, decode, finger_down
from companion.face.display import MemoryDisplay
from companion.face.factory import make_touch, pick_touch_driver
from companion.face.touch import (Gesture, LongPressTimer, MemoryTouch, RepeatFilter, TouchEvent,
                                  unrotate)
from companion.face.window import classify


# --- decoding the chip's 6 bytes: gesture, fingers, X high, X low, Y high, Y low ---

@pytest.mark.parametrize("code, gesture", [
    (0x01, Gesture.SWIPE_UP), (0x02, Gesture.SWIPE_DOWN),
    (0x03, Gesture.SWIPE_LEFT), (0x04, Gesture.SWIPE_RIGHT),
    (0x05, Gesture.TAP), (0x0B, Gesture.DOUBLE_TAP),
    (0x0C, Gesture.LONG_PRESS),
])
def test_decode_knows_each_gesture(code, gesture):
    assert decode([code, 1, 0, 120, 0, 120]).gesture is gesture


def test_decode_joins_the_12_bit_coordinates():
    # X = 0x0EF = 239, Y = 0x10A = 266; the top 4 bits of each high byte are flags, ignored
    event = decode([0x05, 1, 0xF0, 0xEF, 0x81, 0x0A])
    assert (event.x, event.y) == (239, 266)


def test_decode_ignores_no_gesture_and_unknown_codes():
    assert decode([0x00, 1, 0, 10, 0, 10]) is None
    assert decode([0x42, 1, 0, 10, 0, 10]) is None


# --- rotation: panel coordinates back to picture coordinates ---

@pytest.mark.parametrize("rotation, panel, picture", [
    (0, (10, 20), (10, 20)),
    (90, (10, 20), (20, 229)),    # 240 - 1 - 10
    (180, (10, 20), (229, 219)),
    (270, (10, 20), (219, 10)),
])
def test_unrotate_moves_the_point(rotation, panel, picture):
    event = unrotate(TouchEvent(Gesture.TAP, *panel), rotation, 240, 240)
    assert (event.x, event.y) == picture


@pytest.mark.parametrize("rotation, panel_swipe, picture_swipe", [
    (0, Gesture.SWIPE_UP, Gesture.SWIPE_UP),
    (90, Gesture.SWIPE_RIGHT, Gesture.SWIPE_UP),  # panel's right is the picture's up
    (90, Gesture.SWIPE_DOWN, Gesture.SWIPE_RIGHT),
    (180, Gesture.SWIPE_LEFT, Gesture.SWIPE_RIGHT),
    (270, Gesture.SWIPE_UP, Gesture.SWIPE_RIGHT),
])
def test_unrotate_turns_swipes(rotation, panel_swipe, picture_swipe):
    assert unrotate(TouchEvent(panel_swipe, 0, 0), rotation, 240, 240).gesture is picture_swipe


def test_unrotate_then_rotating_back_is_where_we_started():
    event = TouchEvent(Gesture.SWIPE_LEFT, 30, 70)
    for rotation in (90, 180, 270):
        back = unrotate(unrotate(event, rotation, 240, 240), 360 - rotation, 240, 240)
        assert back == event


# --- mouse clicks in the PC window ---

@pytest.mark.parametrize("dx, dy, held, gesture", [
    (0, 0, 0.1, Gesture.TAP),
    (3, -2, 0.2, Gesture.TAP),        # a wobbly click is still a tap
    (0, 0, 1.0, Gesture.LONG_PRESS),
    (60, 5, 0.2, Gesture.SWIPE_RIGHT),
    (-60, 5, 0.2, Gesture.SWIPE_LEFT),
    (5, -60, 0.2, Gesture.SWIPE_UP),  # screen y grows downwards
    (5, 60, 1.5, Gesture.SWIPE_DOWN),  # a slow drag is still a swipe
])
def test_classify_mouse(dx, dy, held, gesture):
    assert classify(dx, dy, held) is gesture


# --- the fake, config and factory ---

def test_memory_touch_reports_until_closed():
    seen = []
    touch = MemoryTouch()
    touch.start(seen.append)
    touch.press(Gesture.TAP, 5, 6)
    touch.close()
    touch.press(Gesture.TAP)
    assert seen == [TouchEvent(Gesture.TAP, 5, 6)]


def test_touch_defaults_match_the_waveshare_wiring():
    config = TouchConfig()
    assert (config.i2c_bus, config.address) == (1, 0x15)
    assert (config.pins.interrupt, config.pins.rst) == (4, 17)


def test_touch_config_rejects_impossible_values():
    with pytest.raises(ValidationError):
        TouchConfig(address=0x99)  # I2C addresses stop at 0x77
    with pytest.raises(ValidationError):
        TouchConfig(pins={"int": 4})  # typo: the key is "interrupt"


def test_auto_follows_the_display():
    config = TouchConfig(i2c_bus=99)  # /dev/i2c-99 exists nowhere
    assert pick_touch_driver(config, "window") == "window"
    assert pick_touch_driver(config, "gc9a01") == "none"   # screen but no I2C bus
    assert pick_touch_driver(TouchConfig(), "memory") == "none"  # tests on the Pi stay off the chip
    assert pick_touch_driver(TouchConfig(), "none") == "none"
    assert pick_touch_driver(TouchConfig(driver="memory"), "gc9a01") == "memory"


def test_make_touch():
    display = MemoryDisplay()
    assert isinstance(make_touch(TouchConfig(driver="memory"), DisplayConfig(), display), MemoryTouch)
    assert make_touch(TouchConfig(driver="none"), DisplayConfig(), display) is None
    with pytest.raises(ValueError):  # the window touch needs the window display
        make_touch(TouchConfig(driver="window"), DisplayConfig(), display)


# --- repeats: the CST816T reports a held press or a swipe every ~12 ms ---

def passed(gestures_and_times, gap_s=0.15):
    f = RepeatFilter(gap_s)
    return [(g, t) for g, t in gestures_and_times if f.fresh(g, t)]


def test_a_long_hold_is_one_long_press():
    reports = [(Gesture.LONG_PRESS, i * 0.012) for i in range(200)]  # 2.4 s of repeats
    assert passed(reports) == [(Gesture.LONG_PRESS, 0.0)]


def test_two_separate_swipes_both_count():
    reports = [(Gesture.SWIPE_LEFT, 0.0), (Gesture.SWIPE_LEFT, 0.012),
               (Gesture.SWIPE_LEFT, 0.29), (Gesture.SWIPE_LEFT, 0.30)]  # from the Pi log
    assert [t for _, t in passed(reports)] == [0.0, 0.29]


def test_a_different_gesture_always_counts():
    reports = [(Gesture.SWIPE_UP, 0.0), (Gesture.SWIPE_RIGHT, 0.01), (Gesture.TAP, 0.02)]
    assert len(passed(reports)) == 3


# --- our own long press (the chip takes ~2 s) ---

DOWN, LIFTED, CONTACT = 0, 1, 2


def report(x, y, fingers=1, event=CONTACT, gesture=0x00):
    """Bytes the chip sends: gesture, fingers, event<<6 | X high, X low, Y high, Y low."""
    return [gesture, fingers, (event << 6) | (x >> 8), x & 0xFF, y >> 8, y & 0xFF]


def hold(x, y, seconds, every=0.01, start=0.0, drift=0):
    """Reports for a finger held still (or drifting drift px per report) for seconds."""
    n = int(seconds / every)
    return [(report(x + drift * i, y, event=DOWN if i == 0 else CONTACT), start + i * every)
            for i in range(n)]


def gestures(reader, reports):
    return [e for data, now in reports for e in reader.read(data, now)]


def test_finger_down_reads_count_and_event():
    assert finger_down(report(10, 10, event=DOWN))
    assert finger_down(report(10, 10, event=CONTACT))
    assert not finger_down(report(10, 10, event=LIFTED))
    assert not finger_down(report(10, 10, fingers=0))


def test_long_press_fires_once_after_hold_s():
    reader = ReportReader(long_press_s=0.8)
    found = []
    for data, now in hold(100, 120, 2.5):
        for event in reader.read(data, now):
            found.append((event, now))
    assert len(found) == 1
    event, when = found[0]
    assert event == TouchEvent(Gesture.LONG_PRESS, 100, 120)
    assert 0.8 <= when < 0.82


def test_the_chips_own_late_long_press_is_ignored():
    reader = ReportReader(long_press_s=0.8)
    reports = hold(100, 120, 1.0) + [(report(100, 120, gesture=0x0C), 2.0 + i * 0.012)
                                      for i in range(20)]
    assert [e.gesture for e in gestures(reader, reports)] == [Gesture.LONG_PRESS]


def test_a_slow_swipe_is_not_a_long_press():
    reader = ReportReader(long_press_s=0.8)
    reports = hold(60, 120, 1.5, drift=1)  # 1 px per report: well past 15 px by 0.8 s
    reports.append((report(210, 120, gesture=0x04), 1.5))  # the chip calls it a swipe right
    assert [e.gesture for e in gestures(reader, reports)] == [Gesture.SWIPE_RIGHT]


def test_lifting_resets_the_timer():
    reader = ReportReader(long_press_s=0.8)
    reports = (hold(100, 100, 0.5)
               + [(report(100, 100, event=LIFTED), 0.5)]
               + hold(100, 100, 0.5, start=0.6))  # two short touches: 0.5 s each
    assert gestures(reader, reports) == []


def test_taps_still_come_from_the_chip():
    reader = ReportReader(long_press_s=0.8)
    reports = hold(50, 60, 0.1) + [(report(50, 60, event=LIFTED, gesture=0x05), 0.1)]
    assert gestures(reader, reports) == [TouchEvent(Gesture.TAP, 50, 60)]


def test_long_press_s_0_leaves_it_to_the_chip():
    reader = ReportReader(long_press_s=0)
    reports = [(report(100, 120, gesture=0x0C), 2.0 + i * 0.012) for i in range(20)]
    assert gestures(reader, reports) == [TouchEvent(Gesture.LONG_PRESS, 100, 120)]


def test_long_press_timer_needs_a_new_touch_to_fire_again():
    timer = LongPressTimer(hold_s=0.5)
    fired = [timer.update(True, 10, 10, t / 100) for t in range(200)]  # 2 s held
    assert sum(e is not None for e in fired) == 1
    timer.update(False, 0, 0, 2.0)
    fired = [timer.update(True, 10, 10, 2.1 + t / 100) for t in range(60)]
    assert sum(e is not None for e in fired) == 1


def test_window_long_press_follows_config():
    assert classify(0, 0, 0.5, long_press_s=0.4) is Gesture.LONG_PRESS
    assert classify(0, 0, 0.5, long_press_s=0.8) is Gesture.TAP

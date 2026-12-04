from companion.ears.wake_test import Row, build_table, count_wakes, miss_rate, suggest

FRAME_MS = 80  # so a 2 s cooldown = 25 frames


def test_counts_each_wake_once_thanks_to_cooldown():
    # A score that stays high for 5 frames is one long "heyyy", not five wakes
    assert count_wakes([0.1, 0.9, 0.9, 0.9, 0.9, 0.9, 0.1], 0.5, FRAME_MS) == 1


def test_counts_two_wakes_far_enough_apart():
    scores = [0.9] + [0.0] * 30 + [0.9]  # 31 frames apart = 2.5 s
    assert count_wakes(scores, 0.5, FRAME_MS) == 2


def test_second_wake_inside_cooldown_is_ignored():
    scores = [0.9] + [0.0] * 10 + [0.9]  # 11 frames apart = under 1 s
    assert count_wakes(scores, 0.5, FRAME_MS) == 1


def test_threshold_is_inclusive_like_the_live_app():
    assert count_wakes([0.5], 0.5, FRAME_MS) == 1
    assert miss_rate([0.5], 0.5) == 0


def test_miss_rate():
    assert miss_rate([0.9, 0.8, 0.3, 0.2], 0.5) == 0.5


def test_table_turns_counts_into_per_hour():
    # 1 false wake in 30 minutes of "no" audio = 2 per hour
    rows = build_table([0.9, 0.9], [[0.0, 0.7, 0.0]], no_seconds=1800,
                       frame_ms=FRAME_MS, thresholds=[0.6, 0.8])
    assert rows[0] == Row(0.6, 0.0, 2.0)
    assert rows[1] == Row(0.8, 0.0, 0.0)


def test_suggest_picks_lowest_passing_threshold():
    rows = [Row(0.3, 0.0, 5.0), Row(0.5, 0.0, 0.0), Row(0.7, 0.1, 0.0)]
    assert suggest(rows).threshold == 0.5


def test_suggest_none_when_nothing_passes():
    assert suggest([Row(0.3, 0.0, 5.0), Row(0.7, 0.2, 0.0)]) is None


def test_training_clips_never_go_in_the_test_folder():
    from companion.ears.wake_test import FOLDER, yes_folder
    assert yes_folder(train=False) == FOLDER / "yes"
    assert yes_folder(train=True) != FOLDER / "yes"
    assert FOLDER not in yes_folder(train=True).parents

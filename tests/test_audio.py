import numpy as np

from companion.audio.samples import apply_volume, frame_samples, pick_channel, to_channels


def test_frame_samples_matches_openwakeword():
    assert frame_samples(16000, 80) == 1280


def test_pick_channel_takes_one_column():
    block = np.array([[1, 10], [2, 20], [3, 30]], dtype=np.int16)
    assert pick_channel(block, 1).tolist() == [10, 20, 30]


def test_half_volume_halves_samples():
    samples = np.array([1000, -1000], dtype=np.int16)
    assert apply_volume(samples, 0.5).tolist() == [500, -500]


def test_half_volume_halves_samples_1():
    samples = np.array([2000, -2000], dtype=np.int16)
    assert apply_volume(samples, 0.5).tolist() == [1000, -1000]


def test_volume_keeps_16_bit():
    samples = np.array([32767, -32768], dtype=np.int16)
    result = apply_volume(samples, 1.0)
    assert result.dtype == np.int16
    assert result.tolist() == [32767, -32768]


def test_to_channels_copies_mono():
    mono = np.array([1, 2], dtype=np.int16)
    assert to_channels(mono, 2).tolist() == [[1, 1], [2, 2]]

def test_wav_round_trip(tmp_path):
    from companion.audio.wavfile import read_wav, write_wav

    samples = np.array([0, 1000, -1000, 32767, -32768], dtype=np.int16)
    path = tmp_path / "sub" / "clip.wav"
    write_wav(path, samples, 16000)
    loaded, rate = read_wav(path)
    assert rate == 16000
    assert loaded.tolist() == samples.tolist()


def test_tone_has_the_right_length_and_fades():
    from companion.audio.samples import tone

    beep = tone(880, 100, 16000)
    assert len(beep) == 1600
    assert beep.dtype == np.int16
    assert abs(int(beep[0])) < 100 and abs(int(beep[-1])) < 100  # faded, no click
    assert np.abs(beep).max() > 9000  # but loud in the middle


def test_resample_changes_length_by_the_rate_ratio():
    from companion.audio.samples import resample, tone

    beep = tone(440, 1000, 22050)  # 1 second at 22050 Hz
    converted = resample(beep, 22050, 48000)
    assert len(converted) == 48000
    assert converted.dtype == np.int16
    assert resample(beep, 22050, 22050) is beep  # same rate: untouched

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

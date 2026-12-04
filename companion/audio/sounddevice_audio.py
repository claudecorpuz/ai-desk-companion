import asyncio
from collections.abc import AsyncIterator

import numpy as np
import sounddevice as sd

from companion.audio.samples import apply_volume, frame_samples, pick_channel, resample, to_channels
from companion.config import AudioConfig

PLAY_MARGIN_S = 2.0  # how much longer than the sound itself playing may take


class SoundDeviceAudioIn:
    def __init__(self, config: AudioConfig):
        self.config = config
        self.frame_size = frame_samples(config.sample_rate, config.frame_ms)

    async def frames(self) -> AsyncIterator[np.ndarray]:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[np.ndarray] = asyncio.Queue(maxsize=50)

        def put(chunk: np.ndarray) -> None:
            # Runs on the asyncio thread. If we fall behind, drop the oldest
            # chunk so July always hears what's happening now.
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(chunk)

        def on_audio(block, frame_count, time_info, status) -> None:
            # Runs on sounddevice's own thread: hand the chunk over safely
            loop.call_soon_threadsafe(put, pick_channel(block, self.config.use_channel))

        with sd.InputStream(
            device=self.config.input_device,
            samplerate=self.config.sample_rate,
            channels=self.config.channels,
            dtype="int16",
            blocksize=self.frame_size,
            callback=on_audio,
        ):
            while True:
                yield await queue.get()


class SoundDeviceAudioOut:
    def __init__(self, config: AudioConfig):
        self.config = config

    async def play(self, samples: np.ndarray, sample_rate: int) -> None:
        samples = apply_volume(samples, self.config.volume)
        # sd.play blocks until done, so run it on a worker thread. If the speaker gets stuck
        # (seen 4 Dec 2026 after replugging the ReSpeaker), give up after the sound's own
        # length plus a margin, so July carries on instead of freezing.
        limit = len(samples) / sample_rate + PLAY_MARGIN_S
        try:
            await asyncio.wait_for(asyncio.to_thread(self._play_blocking, samples, sample_rate),
                                   timeout=limit)
        except TimeoutError:
            sd.stop()  # ask PortAudio to let go; the stuck worker thread ends if it can
            raise RuntimeError(f"the speaker didn't finish a {limit - PLAY_MARGIN_S:.1f} s sound "
                               f"in {limit:.1f} s; unplug/replug the ReSpeaker or reboot") from None

    def _play_blocking(self, samples: np.ndarray, sample_rate: int) -> None:
        device = sd.query_devices(self.config.output_device, "output")
        channels = device["max_output_channels"]
        try:
            sd.check_output_settings(device=self.config.output_device, channels=channels,
                                     dtype="int16", samplerate=sample_rate)
        except sd.PortAudioError:
            # The speaker can't play this rate (e.g. Piper's 22050 Hz): convert to its own rate
            device_rate = int(device["default_samplerate"])
            samples, sample_rate = resample(samples, sample_rate, device_rate), device_rate
        sd.play(to_channels(samples, channels), sample_rate,
                device=self.config.output_device, blocking=True)
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    # Reject unknown keys, so a typo like "modle:" fails loudly
    model_config = ConfigDict(extra="forbid")


class BrainConfig(StrictModel):
    provider: Literal["anthropic", "openai", "azure_openai", "ollama"] = "anthropic"
    model: str
    deep_model: str | None = None
    effort: Literal["low", "medium", "high"] = "low"
    max_tokens: int = Field(default=400, gt=0, le=4096)
    history_turns: int = Field(default=20, ge=0)


class PersonaConfig(StrictModel):
    file: Path
    moods: list[str] = Field(min_length=1)
    langs: list[str] = Field(min_length=1)


class AudioConfig(StrictModel):
    input_device: str
    output_device: str
    sample_rate: int = Field(default=16000, gt=0)
    channels: int = Field(default=2, ge=1)
    use_channel: int = Field(default=0, ge=0)
    frame_ms: int = Field(default=80, gt=0, le=1000)
    volume: float = Field(default=0.8, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def channel_exists(self) -> "AudioConfig":
        # use_channel counts from 0, so with 2 channels only 0 or 1 are valid
        if self.use_channel >= self.channels:
            raise ValueError(
                f"use_channel {self.use_channel} doesn't exist; "
                f"the device has {self.channels} channels (0 to {self.channels - 1})"
            )
        return self


class SttConfig(StrictModel):
    engine: Literal["faster_whisper", "azure"] = "faster_whisper"
    model: Literal["tiny", "base", "small", "medium", "large-v3-turbo"] = "base"
    language: Literal["auto", "en", "tl"] = "auto"
    compute_type: Literal["int8", "float32"] = "int8"
    beam_size: int = Field(default=1, ge=1, le=10)
    threads: int = Field(default=4, ge=1, le=16)
    hint_words: list[str] = Field(default_factory=list)
    max_seconds: float = Field(default=15, gt=0, le=60)
    start_timeout_s: float = Field(default=5, gt=0, le=30)
    end_silence_ms: int = Field(default=800, ge=200, le=5000)
    silence_threshold: int = Field(default=500, ge=0, le=32767)
    fallback_model: Literal["tiny", "base", "small"] | None = "tiny"


class WakeConfig(StrictModel):
    # A built-in model name (e.g. "hey_jarvis") or the path to a trained .onnx file
    model: str = "hey_jarvis"
    threshold: float = Field(default=0.5, gt=0.0, lt=1.0)


class TtsConfig(StrictModel):
    # Which engine speaks each language the brain can tag
    routes: dict[str, Literal["piper", "azure"]] = Field(
        default_factory=lambda: {"en": "piper", "tl": "azure", "taglish": "azure"}
    )
    backup: Literal["piper", "azure"] = "piper"  # used when the chosen engine fails
    piper_voice: str = "en_GB-alan-medium"
    azure_voice: str = "fil-PH-AngeloNeural"
    azure_pitch: int = Field(default=0, ge=-50, le=50)  # percent; 0 = the voice's own pitch
    voices_dir: Path = Path("data/voices")     # downloaded Piper voices (git-ignored)
    speed: float = Field(default=1.0, ge=0.5, le=2.0)


class ConversationConfig(StrictModel):
    follow_up_seconds: float = Field(default=5, ge=0, le=30)  # 0 = always need the wake word
    beep: bool = True  # beep after the wake word


class DisplayPins(StrictModel):
    # BCM GPIO numbers (not physical pin numbers). Waveshare demo defaults.
    dc: int = Field(default=25, ge=0, le=27)   # data/command flag
    rst: int = Field(default=27, ge=0, le=27)  # reset
    bl: int = Field(default=18, ge=0, le=27)   # backlight (PWM)


class DisplayConfig(StrictModel):
    # auto = the real screen if this machine has SPI (the Pi), else a window (the PC)
    driver: Literal["auto", "gc9a01", "window", "memory", "none"] = "auto"  # none = no face
    width: int = Field(default=240, gt=0, le=2000)
    height: int = Field(default=240, gt=0, le=2000)
    shape: Literal["round", "rect"] = "round"
    rotation: Literal[0, 90, 180, 270] = 0   # turn the picture to match how the screen is mounted
    brightness: int = Field(default=100, ge=0, le=100)  # percent
    spi_bus: int = Field(default=0, ge=0)
    spi_device: int = Field(default=0, ge=0)  # chip select: 0 = CE0 (GPIO8)
    spi_mhz: float = Field(default=40, gt=0, le=80)
    pins: DisplayPins = Field(default_factory=DisplayPins)
    window_scale: int = Field(default=2, ge=1, le=4)  # PC preview: 2 = twice the real size


class TouchReaction(StrictModel):
    mood: str                                       # one of the face's moods
    seconds: float = Field(default=1.5, gt=0, le=30)  # how long it shows before neutral again


def _default_touch_reactions() -> dict[str, TouchReaction]:
    return {"tap": TouchReaction(mood="happy", seconds=1.5),
            "double_tap": TouchReaction(mood="surprised", seconds=1.0),
            "long_press": TouchReaction(mood="love", seconds=2.5)}


class FaceConfig(StrictModel):
    fps: int = Field(default=20, ge=1, le=60)            # frames per second (screen max ~34)
    mood_seconds: float = Field(default=0.3, ge=0, le=5)  # how long a change of mood takes
    blink_min_s: float = Field(default=2.0, gt=0)         # a blink every 2..6 s, at random
    blink_max_s: float = Field(default=6.0, gt=0)
    double_blink: float = Field(default=0.2, ge=0, le=1)  # chance a blink is a double blink
    glance: bool = True                                   # look around now and then when idle
    glance_min_s: float = Field(default=2.0, gt=0)
    glance_max_s: float = Field(default=7.0, gt=0)
    breathe_px: float = Field(default=1.5, ge=0, le=10)   # slow up-down bob, in pixels (0 = off)
    sleepy_after_min: float = Field(default=5, ge=0)      # idle this long -> sleepy face (0 = never)
    # What a touch does while July is idle. Swipes aren't here: they move his eyes.
    touch_reactions: dict[Literal["tap", "double_tap", "long_press"], TouchReaction] = Field(
        default_factory=_default_touch_reactions)

    @model_validator(mode="after")
    def ranges_in_order(self) -> "FaceConfig":
        if self.blink_min_s > self.blink_max_s or self.glance_min_s > self.glance_max_s:
            raise ValueError("each *_min_s must be no bigger than its *_max_s")
        return self


class TouchPins(StrictModel):
    # BCM GPIO numbers. Waveshare demo defaults. ("int" would clash with Python's int type.)
    interrupt: int = Field(default=4, ge=0, le=27)  # TP_INT: the chip pulls it low when touched
    rst: int = Field(default=17, ge=0, le=27)       # TP_RST: reset, also wakes the chip


class TouchConfig(StrictModel):
    # auto = the touch chip if this machine has the I2C bus (the Pi), else mouse clicks
    # in the preview window (the PC)
    driver: Literal["auto", "cst816s", "window", "memory", "none"] = "auto"
    i2c_bus: int = Field(default=1, ge=0)                # /dev/i2c-1 = pins 3 (SDA) and 5 (SCL)
    address: int = Field(default=0x15, ge=0x03, le=0x77)  # CST816S; i2cdetect showed 15
    # Hold this long = long press. 0 = let the chip decide (~2 s on the CST816T, but far
    # fewer I2C reads: only worth it on a slow board like a Pi Zero)
    long_press_s: float = Field(default=0.8, ge=0, le=5)
    pins: TouchPins = Field(default_factory=TouchPins)


class ServoConfig(StrictModel):
    channel: int = Field(ge=1, le=4)                       # as printed on the PiicoDev board
    min_us: float = Field(default=500, ge=200, le=1500)    # pulse at 0 degrees
    max_us: float = Field(default=2500, ge=1500, le=2800)  # pulse at range_deg degrees
    range_deg: float = Field(default=180, gt=0, le=360)    # how far min_us..max_us turns it
    # Safe range and centre in servo degrees, found in step 3 (calibrate). The defaults stay
    # well inside 0..180 so an uncalibrated head can't hit its stops or pull the cables.
    center_deg: float = Field(default=90, ge=0, le=360)
    min_deg: float = Field(default=45, ge=0, le=360)
    max_deg: float = Field(default=135, ge=0, le=360)
    invert: bool = False  # true if the servo turns the opposite way to what July means

    @model_validator(mode="after")
    def _limits_make_sense(self) -> "ServoConfig":
        if not self.min_deg <= self.center_deg <= self.max_deg <= self.range_deg:
            raise ValueError("need min_deg <= center_deg <= max_deg <= range_deg")
        return self


class HeadConfig(StrictModel):
    # auto = the servo board if this machine has the I2C bus (the Pi), else a preview window (the PC)
    driver: Literal["auto", "pca9685", "window", "memory", "none"] = "auto"
    i2c_bus: int = Field(default=1, ge=0)                 # shared with the touch chip (pins 3 and 5)
    address: int = Field(default=0x44, ge=0x03, le=0x77)  # PiicoDev Servo Driver default
    pwm_hz: float = Field(default=50, ge=40, le=200)      # servos want a pulse every 20 ms (50 Hz)
    pan: ServoConfig = Field(default_factory=lambda: ServoConfig(channel=1))   # turns left-right
    tilt: ServoConfig = Field(default_factory=lambda: ServoConfig(channel=2))  # nods up-down, or leans (tilt_mode)
    # How the tilt servo is mounted: nod = the head tips up/down (+ = looks up);
    # roll = the bracket is turned 90 degrees so the head cocks sideways (+ = leans to HIS right)
    tilt_mode: Literal["nod", "roll"] = "nod"
    speed_dps: float = Field(default=90, gt=0, le=600)     # top speed, degrees per second
    update_hz: int = Field(default=50, ge=5, le=100)       # how often a move sends a new pulse
    relax_after_s: float = Field(default=2, ge=0, le=60)   # still this long -> servos go limp (0 = never)
    liveliness: float = Field(default=1.0, ge=0, le=2)     # size of nods, wiggles, glances (0 = head stays put)
    idle_glances: bool = True                              # turn along with the eyes' glances when idle
    sleepy_after_min: float = Field(default=5, ge=0)       # idle this long -> head droops (0 = never)

    @model_validator(mode="after")
    def _different_channels(self) -> "HeadConfig":
        if self.pan.channel == self.tilt.channel:
            raise ValueError("head.pan and head.tilt need different channels")
        return self


class VisionConfig(StrictModel):
    enabled: bool = True          # false = camera off: July never looks (privacy switch)
    # auto = the Pi camera if Picamera2 is installed, else a webcam if one opens, else the
    # pictures in files_path (so the PC can test vision without a camera)
    driver: Literal["auto", "picamera2", "webcam", "files", "memory", "none"] = "auto"
    width: int = Field(default=640, ge=64, le=4096)    # picture size asked of the camera
    height: int = Field(default=480, ge=64, le=4096)
    fps: float = Field(default=10, gt=0, le=60)         # pictures per second July looks at
    webcam_index: int = Field(default=0, ge=0)          # 0 = the first webcam
    files_path: Path = Path("data/test-images")         # a folder of pictures or one video file
    rotation: Literal[0, 90, 180, 270] = 0              # turn the picture to match how the camera is mounted
    hflip: bool = False                                 # mirror left-right
    vflip: bool = False                                 # flip upside down
    models_dir: Path = Path("data/models")              # YuNet + SFace (git-ignored; `vision models` downloads them)
    detect_score: float = Field(default=0.8, gt=0, lt=1)  # how sure YuNet must be that it's a face
    window_scale: float = Field(default=1.0, gt=0, le=4)  # PC preview size
    faces_dir: Path = Path("data/faces")                # known faces, one .npy each (biometric: git-ignored)
    match_threshold: float = Field(default=0.363, gt=0, lt=1)  # SFace cosine similarity: at or above = same person
    enrol_shots: int = Field(default=10, ge=1, le=50)   # shots averaged when enrolling someone
    fov_deg: tuple[float, float] = (66.0, 41.0)         # camera's angle of view (width, height); Camera Module 3
    lean_correction: float = Field(default=1.0, ge=-1, le=1)  # turn the picture back by the head's lean (roll):
                                                        # 1 = on, -1 = other way, 0 = off
    follow: bool = True                                 # turn the head towards the biggest face
    follow_deadband: float = Field(default=0.1, ge=0, lt=1)  # this close to the middle (-1..1) = centred
    recognise_every_s: float = Field(default=1.0, gt=0, le=60)  # who is it? (SFace is the slow part)
    lost_after_s: float = Field(default=2.0, gt=0, le=60)      # no face this long = gone
    still_here_s: float = Field(default=30, gt=0, le=600)      # repeat FaceSeen this often while you stay
    greet: bool = True                                  # say hello when someone he knows turns up
    greet_every_min: float = Field(default=120, ge=0)   # at most once per person per this many minutes


class AppConfig(StrictModel):
    brain: BrainConfig
    persona: PersonaConfig
    audio: AudioConfig
    stt: SttConfig
    wake: WakeConfig
    tts: TtsConfig
    conversation: ConversationConfig
    display: DisplayConfig = Field(default_factory=DisplayConfig)
    face: FaceConfig = Field(default_factory=FaceConfig)
    touch: TouchConfig = Field(default_factory=TouchConfig)
    head: HeadConfig = Field(default_factory=HeadConfig)
    vision: VisionConfig = Field(default_factory=VisionConfig)


def load_config(path: str | Path = "config.yaml") -> AppConfig:
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return AppConfig.model_validate(data)
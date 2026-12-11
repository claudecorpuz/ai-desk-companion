# July — AI desk companion

July is a desk robot that runs on a Raspberry Pi 5. He wakes when you say "hey July", talks through Claude (the Anthropic API), and speaks English, Tagalog or Taglish using Azure Speech. He shows an animated face on a round 240 × 240 screen and turns his head with pan-tilt servos.

Planned: face recognition with the camera, and a phone settings app.

## Hardware

- Parts list: [hardware/bom.md](hardware/bom.md)
- Screen wiring: [hardware/screen-wiring.html](hardware/screen-wiring.html)
- Servo wiring: [hardware/head-wiring.md](hardware/head-wiring.md)

## Set up the Pi

1. **Flash 64-bit Raspberry Pi OS** with Raspberry Pi Imager. In the OS customisation step, set the hostname, user, Wi-Fi and SSH.
   Check the architecture with `dpkg --print-architecture`. It must print `arm64`. (`uname` can say `aarch64` even on a 32-bit OS, and many libraries only support 64-bit.)

2. **Turn on SPI and I2C**, then reboot:
   ```bash
   sudo raspi-config nonint do_spi 0
   sudo raspi-config nonint do_i2c 0
   sudo reboot
   ```
   Check that `/dev/spidev0.0` and `/dev/i2c-1` exist.

3. **Install system packages:**
   ```bash
   sudo apt install -y libportaudio2 libopenblas0 swig liblgpio-dev i2c-tools
   ```
   - `libportaudio2`: needed by `sounddevice` for audio.
   - `libopenblas0`: the piwheels build of numpy links to it.
   - `swig` and `liblgpio-dev`: pip compiles `lgpio` from source, because there is no Python 3.13 wheel.
   - `i2c-tools`: gives you `i2cdetect -y 1` to scan the I2C bus.

4. **Clone the repo and create a virtual environment:**
   ```bash
   git clone <repo-url> ~/ai-desk-companion
   cd ~/ai-desk-companion
   python3 -m venv .venv
   source .venv/bin/activate
   ```

5. **Install the Python packages in two steps:**
   ```bash
   pip install -r requirements.txt
   pip install --no-deps -r requirements-nodeps.txt
   ```
   openWakeWord lists `tflite-runtime`, which has no Python 3.13 build. So we install it without its dependencies. It runs on `onnxruntime`, which is pinned in `requirements.txt`.

6. **Add your secrets** to a `.env` file in the project folder. Never commit this file.
   ```
   ANTHROPIC_API_KEY=...
   AZURE_SPEECH_KEY=...
   AZURE_SPEECH_REGION=...
   ```
   Then restrict the file: `chmod 600 .env`

7. **Copy the wake word model.** `data/wakeword/hey_july.onnx` is not in git. Copy it from the PC with `scp`. It was trained with `tools/wakeword/` (WSL2 on a PC with an NVIDIA GPU). See [tools/wakeword/README.md](tools/wakeword/README.md).

8. **Run the tests:**
   ```bash
   python -m pytest -q
   ```

## Run

Start the full robot:

```bash
python -m companion
```

Handy tools:

| Command | What it does |
|---|---|
| `python -m companion.audio levels` | Shows mic levels, to set `silence_threshold` |
| `python -m companion.face test` | Runs a screen test through the real driver |
| `python -m companion.face sheet` | Draws all the moods to a picture |
| `python -m companion.face moods` | Shows each mood on the screen |
| `python -m companion.face demo` | Runs an animation demo |
| `python -m companion.face pet` | Runs the face with touch reactions |
| `python -m companion.face touch` | Prints touch gestures |
| `python -m companion.head info` | Checks the servo board is found |
| `python -m companion.head find` | Wiggles each servo output, to find the channel order |
| `python -m companion.head center` | Moves both servos to the centre |
| `python -m companion.head calibrate` | Sets the safe angle limits in `config.yaml` |
| `python -m companion.head demo` | Runs a head movement demo |
| `python -m companion.ears.wake_test record yes 20` | Records 20 "hey July" clips |
| `python -m companion.ears.wake_test record no 10` | Records 10 minutes of talk that must not wake him |
| `python -m companion.ears.wake_test score` | Scores the recordings with the wake word model in `config.yaml` |

Use the `record` commands for the wake word tests. Keep the recordings out of git. They are your voice.

## On a PC

The same code runs on Windows and Linux, for development. In `config.yaml`, `driver: auto` opens preview windows for the face and the head instead of using real hardware. Pi-only packages (`spidev`, `lgpio`, `smbus2`) are skipped on other systems by the markers in `requirements.txt`.

## Configuration

Everything you might change is in `config.yaml`. It is checked with pydantic when July starts. Pins, I2C buses and device names live there, not in the code. Secrets stay in `.env`.

Main sections: `brain`, `persona`, `audio`, `stt`, `wake`, `tts`, `conversation`, `display`, `face`, `touch`, `head`.

## Troubleshooting

- **Steady red LED and no boot after wiring:** the Pi's power chip has cut off, usually because of a short. Unplug the Pi fully for about 5 minutes. Then add the wires again in small batches and check the pins before you power on.
- **ReSpeaker misbehaves after you replug it:** run `sudo reboot`.
- **`libopenblas.so.0: cannot open shared object file`:** install the package with `sudo apt install -y libopenblas0`.

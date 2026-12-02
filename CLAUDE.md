# Desk Companion Robot — project context

This file carries over the planning done in a claude.ai chat (28 Nov 2026) so Claude Code can continue from there.

## Sync rules (read first)
This file is the shared memory between two places I work: the **claude.ai mobile chat** (on the go) and **Claude Code on my PC** (`C:\ClaudeAIRobotProject`). Both read and write it through this GitHub repo: `claudecorpuz/ai-desk-companion`.
- **At the start of every session, run `git pull`** so you see notes added from the other side.
- **When a decision is made or I share an insight**, add a dated line to the "Decisions and insights log" at the bottom, then commit and push straight away.
- **Switching places:** on the PC, `/switch-mobile` writes a handover entry (where we are, next steps) before moving to the chat; `/switch-pc` pulls and summarises what the chat added when coming back. In the chat, start with "Read CLAUDE.md and continue from the latest handover", and log decisions here so the PC sees them.
- Keep the rest of this file current: if a decision changes a section above (parts, architecture, phases), update that section too.
- Never commit `.env` or API keys.

## Who I am and how to work with me
- Claude (Adrian Claude Corpuz), Sydney. **Call me Claude (not Adrian); pronouns he/him.** Dynamics 365 developer (C#, JavaScript, Azure). New to Python and Raspberry Pi.
- **I want to learn, not just copy.** Explain what each piece of code does and *why*, compare with C#/JS where useful, and let me type and run things myself. Give short exercises.
- Give an implementation plan first, before writing or changing code.
- I speak English, Tagalog and Taglish.

## What we're building
**Inday**, a personal, customisable AI desk companion on a Raspberry Pi 5. Personality: witty assistant (dry humour, efficient, helpful first; English by default, Taglish when casual). It:
- listens (wake word), talks through Claude, and speaks replies in English, Tagalog or Taglish
- shows an animated face with emotions on a round screen (Claude picks the mood per reply)
- turns its head (pan-tilt servos) and recognises faces with a camera, greeting me by name and following me
- has a phone-friendly settings app, long-term memory, and a health page
- must stay **maintainable for years**: swappable modules, pinned versions, backups

Later extensions (designed for, not built yet): smart home via Home Assistant (lights, Apple TV, HomeKit Bridge for Siri), conversation/face-event logging with privacy toggles, emotional-support mode (Sonnet for deeper chats, private mode, crisis signposting e.g. Lifeline 13 11 14), portable battery (Geekworm X1200 + 2x18650 under the Pi), optional AI HAT+, optional offline fallback model, 3D-printed enclosure by a friend.

## Hardware (ordered from Core Electronics, 28 Nov 2026, $583.54 incl. Express shipping; received 2 Dec 2026)
- Raspberry Pi 5 8GB, official 27W USB-C PSU, 64GB Pi OS preloaded microSD, Active Cooler, micro-HDMI cable
- ReSpeaker Lite USB 2-Mic Array (No ESP32) + Mono Enclosed Speaker 4R 5W (plugged into the ReSpeaker, for echo cancellation)
- Waveshare 1.28" Round LCD with Touch, 240x240, GC9A01 (SPI) + CST816S touch (I2C); 20cm F/F jumper wires
- Mini Pan-Tilt Kit with micro servos; PiicoDev Servo Driver (4ch) + PiicoDev Adapter for Raspberry Pi + PiicoDev cable; Pi 4 15.3W PSU powers the servos via the driver's USB-C
- Raspberry Pi Camera Module 3 (standard; includes Pi 5 FPC cable) + spare FPC cable
- **Not in the order, needed:** USB-A to USB-C *data* cable (not charge-only) for ReSpeaker → Pi; using a spare from home. Short (≤30cm) suits the enclosure. Add to `hardware/bom.md`.

Dev Pi (my build): hostname `acnc`, SSH `adrianclaude@acnc.local`; **64-bit Raspberry Pi OS** (`arm64`; reflashed with Imager 2 Dec 2026 because the preloaded card was 32-bit `armhf`), set up headless via Imager OS customisation (Raspberry Pi Connect off); SSH, SPI, I2C on (SPI/I2C via `sudo raspi-config nonint do_spi 0` / `do_i2c 0`); system packages `libportaudio2 libopenblas0`; `/dev/i2c-1` and `/dev/spidev0.0` present. The robot is still called Inday; `inday.local` in the Architecture is the planned name for user-facing units.

Open checks when parts arrive: whether the PiicoDev adapter covers pins 1–12; ~~ReSpeaker speaker output works as Pi audio out~~ (confirmed 2 Dec 2026: ALSA card name `Lite`, record and playback OK); verify screen pin map against the Waveshare wiki.

### Planned screen pin map (Waveshare demo defaults)
VCC→3.3V (pin 1), GND→pin 6, DIN→GPIO10 (19), CLK→GPIO11 (23), CS→GPIO8 (24), DC→GPIO25 (22), RST→GPIO27 (13), BL→GPIO18 (12), TP_SDA→GPIO2 (3), TP_SCL→GPIO3 (5), TP_INT→GPIO4 (7), TP_RST→GPIO17 (11).

## Architecture
- One Python app, `asyncio`, run as a systemd service. An **orchestrator** owns a state machine (idle → listening → thinking → speaking) and an event bus; parts never call each other directly.
- Built so far (Phase 2): `companion/events.py` (EventBus + State enum + event dataclasses), `companion/orchestrator.py` (state machine; mic closed while speaking; brain → TagSplitter → SentenceSplitter → synthesize worker → play worker queues; follow-up window; brain told "(wake word)" or "(follow-up)"), `python -m companion` = the real app.
- Modules: `brain/` (Anthropic SDK, streaming, prompt caching, last 20 turns + memory summary), `ears/` (openWakeWord, wake word "hey Inday"; speech-to-text via Azure Speech: auto-detect `en-AU` + `fil-PH`, hint words, region australiaeast, free F0; local faster-whisper `tiny` as offline English fallback; engine chosen by `stt.engine`), `mouth/` (Azure Speech `fil-PH-BlessicaNeural` for all languages, chosen per sentence by the brain's lang tag via `tts.routes`; Piper `en_GB-alba-medium` as offline backup), `face/` (Waveshare GC9A01 driver + Pillow), `head/` (PiicoDev Servo, smoothing, angle limits), `vision/` (Picamera2 + OpenCV YuNet/SFace), `web/` (FastAPI settings + health), memory in SQLite.
- **Phone setup and settings (`web/`):** no keyboard/monitor/SSH needed by users.
  - First boot or after reset: Inday starts a Wi-Fi hotspot ("Inday-Setup", via NetworkManager) and shows a QR code on the round screen; the phone joins and a captive-portal setup wizard opens (home Wi-Fi, owner name, admin PIN, API key + brain provider/model, language/voice/persona, optional face enrolment). Then Inday joins home Wi-Fi and turns the hotspot off.
  - Afterwards: settings, health page and updates at `http://inday.local` (mDNS/avahi) from any phone on the same Wi-Fi.
  - Security: pair a phone with a 6-digit code shown on Inday's screen (proves physical presence), then remember the device; LAN only, never exposed to the internet; API keys are write-only (never shown back); long press / reset button wipes settings and returns to setup mode.
- Everything changeable lives in `config.yaml` (validated with pydantic). API key in `.env` (git-ignored).
- Brain: Claude Haiku (`claude-haiku-5-5`) by default; `claude-sonnet-5-5` for harder/deeper chats. Model names come from config only.
- Brain is **provider-swappable**: `brain/` exposes one interface (e.g. `think(messages) -> reply + mood`, streamed) with an adapter per provider: `anthropic` (default), `openai`, `azure_openai`, `ollama` (local/offline fallback, OpenAI-compatible). `config.yaml` sets `brain.provider`, `brain.model` and `brain.fallback`. Mood comes back in a provider-neutral format (small JSON); provider-only features (prompt caching, tool-call formats) stay inside their adapter. Each provider's API key lives in `.env`.
- Azure Speech (F0 free tier, 5 h/month speech-to-text) in personal subscription, resource group `inday-rg`; keys `AZURE_SPEECH_KEY` / `AZURE_SPEECH_REGION` in `.env`. Same resource will do the Tagalog voice.
- Cost target: under ~A$5/month on Haiku. Uses a separate Claude Console API account (not the claude.ai subscription).

## Project layout
```
desk-companion/
  config.yaml  .env  requirements.txt  README.md
  companion/ main.py orchestrator.py config.py brain/ ears/ mouth/ face/ head/ vision/ web/
  data/  tests/
```

## Phases
0. Prepare (laptop): Console account + API key, GitHub repo, Python 3.11+, VS Code, Git; build the brain and chat in the terminal.
1. Assemble and boot: cooler, SD, setup wizard (shared PC monitor/keyboard), enable SSH/SPI/I2C (done 2 Dec 2026)
   Brain runs on the Pi: repo cloned to `~/ai-desk-companion`, venv, tests pass, terminal chat works (2 Dec 2026).
2. Voice **← we are here** (steps 1–7 done: `python -m companion` runs the full voice loop with Blessica's voice; next step 8 train "hey Inday")  3. Face  4. Head  5. Vision  6. Settings app (phone setup hotspot + QR, `inday.local`, pairing code) + memory

Full build guide (claude.ai doc): https://claude.ai/artifact/476k6LCU8YQES4QKMnseVf
Build log & command runbook (every step and command done so far): https://claude.ai/artifact/Vswk7radGdr9oa4KhmXNyB

## Future miniaturisation and reproducibility
Not being built now, but code and docs must not block it. Once v1 works, I may make smaller copies for friends or even retail.
- **Possible smaller targets:** Pi Zero 2 W; a Compute Module (CM4/CM5) on a custom carrier board; or an ESP32-S3 "thin" robot (screen, mic, speaker, servos) with the AI running on a server or home PC.
- **Rules for code written now:**
  - Each hardware part sits behind a small driver interface (display, audio in/out, servos, camera, touch). The rest of the app only talks to those interfaces, so a new board means new drivers, not a rewrite.
  - Pins, bus numbers, device names, screen size and shape come from `config.yaml`, never hard-coded.
  - Keep heavy work (Claude, speech-to-text, face recognition) swappable between running on the device and running on a remote server, chosen in config.
  - Don't depend on Pi 5-only features unless there's a fallback.
- **Keep in the repo:** a parts list (BOM) with suppliers and prices in `hardware/bom.md`, wiring notes, and later the enclosure STL files.
- **If it ever goes retail (Australia):** RCM compliance (EMC and radio; prefer pre-certified Wi-Fi modules or Compute Modules), lithium battery safety if a battery is built in, Privacy Act for camera and face data (biometric), per-unit AI API costs (subscription or local model), and the "Powered by Raspberry Pi" program.

## Decisions and insights log
Newest first. Format: `- YYYY-MM-DD (chat|pc): note`
- 2026-12-03 (pc): Phase 2 step 7 done: with Blessica for every language, Inday "sounds like one person now" in mixed English/Taglish conversation on the Pi. Next: step 8, train the custom "hey Inday" wake word.
- 2026-12-03 (pc): Decision: one voice for everything. Switching between Alba (British, English) and Blessica (Filipino, Taglish) mid-conversation was too noticeable, so `tts.routes` is now en/tl/taglish → Azure Blessica; Piper alba stays as the offline backup. Trade-off: English replies need internet and start ~1 s later; watch Azure TTS character use in Metrics.
- 2026-12-03 (pc): Inday's Tagalog/Taglish voice: Azure `fil-PH-BlessicaNeural`, picked by ear from Blessica, Blessica HD, Mariela HD, en-GB-Ada multilingual and en-US-Ava multilingual. `tts.routes` picks the engine per brain lang tag (default mix: en → Piper alba, tl/taglish → Azure Blessica; set `en: azure` for one voice everywhere); `tts.backup: piper` speaks if Azure fails. Azure voice adds ~1 s before the first Taglish sentence (network); Piper ~0.05 s.
- 2026-12-03 (pc): Phase 2 step 6 done: first real voice conversations on the Pi via `python -m companion` (hey Jarvis → beep → Azure → Haiku → Piper alba, sentence by sentence → 5 s follow-up window → idle). Inday answered honestly about her limits and replied in Taglish to Taglish. Persona now explains the (wake word)/(follow-up) markers (the planned [ignore] fix). Wake scores drop to ~0.6 when Claude is further away or quieter (threshold 0.5 kept; revisit with the custom "hey Inday" model). Not yet tested: [ignore] with a video playing after the wake word. Piper reads Tagalog with a British accent until step 7.
- 2026-12-03 (pc): Inday's English voice: Piper `en_GB-alba-medium` (British/Scottish female), picked by ear from 6 candidates (jenny_dioco, cori, alba, southern_english_female, amy, lessac). No Australian Piper voice exists. piper-tts 1.8.0 installs on ARM + Python 3.13 with no workarounds; ~10 s of speech made in ~0.2 s on the PC. Voices download to git-ignored `data/voices/`.
- 2026-12-03 (pc): Phase 2 step 4 done: wake word. openWakeWord `hey_jarvis` (onnx) on the Pi woke every time (scores 0.69–0.97, threshold 0.5 kept), no false wakes from normal talk or a YouTube video without the wake word. After the wake word Inday beeps (880 Hz) and streams the request to Azure; Azure never hears the wake word itself. Seen: with a YouTube video playing after the wake word, Inday transcribed the video's conversation for 12 s (until speech stopped / 15 s cap). Handling that is for step 6 (orchestrator) and the persona's [ignore] rule.
- 2026-12-03 (pc): openWakeWord 0.6.0 lists `tflite-runtime` on Linux, which has no Python 3.13 build (only up to 3.11), so a plain pip install fails on the Pi. Fix: it runs on onnxruntime (`inference_framework="onnx"`). Install is now two steps: `pip install -r requirements.txt` then `pip install --no-deps -r requirements-nodeps.txt` (openwakeword only; its real deps onnxruntime, scipy, scikit-learn, tqdm, requests are pinned in requirements.txt). About 1 ms per 80 ms frame on the PC.
- 2026-12-02 (pc): Phase 2 step 3 done: streaming speech-to-text. `SpeechToText.listen(frames)` streams live mic chunks to Azure; text ~1–1.5 s after you stop. Lessons from live tests on the Pi: Azure `auto` picks ONE language from the first second, so Taglish starting in English broke ("kumusta" → "Comma Star"); `language: tl` (fil-PH only) handles English too (5/5 on test WAVs, faster), so it's the default. Room noise ~200 RMS with fan spikes to ~600, voice ~900 at arm's length; `silence_threshold: 430` from `python -m companion.audio levels`; speech needs 2 loud frames in a row (ignores clicks/fan spikes). `end_silence_ms` 800 cut Claude off at natural pauses, now 1200. Hint words: Inday, Adrian, Claude, Corpuz ("Inday" alone can still become "Hintay"/"Hyundai"; the wake word handles it in real use). Whisper `tiny` fallback is English-only (forced `en`) and kicks in on Azure errors (tested with a bad key).
- 2026-12-02 (pc): Back on PC from claude.ai chat. Nothing changed while away. Decision: Claude Code writes step 3f (streaming) and explains it afterwards. Next: step 3f.
- 2026-12-02 (pc): Paused; resume at home on the PC. Phase 2 progress: 1 hardware ✓, 2 audio drivers ✓, 3 speech-to-text: Azure chosen and working on PC and Pi (code pushed in a477dfb). Next is step 3f, streaming: new `SpeechToText.listen(frames) -> Transcript` that streams live mic chunks to Azure and stops at end of speech (max 15 s); Whisper adapter gets a simple loudness-based silence detector (~0.8 s quiet = done); fall back to Whisper if Azure fails (quota/no internet); try-it script reports time from when you stop talking. Open question for Claude: should Claude Code write 3f (then explain), or should he type it piece by piece? Then steps 4 wake word, 5 Piper English voice, 6 orchestrator, 7 Azure Tagalog voice, 8 train "hey Inday".
- 2026-12-02 (pc): Azure Speech works on the Pi too (Azure SDK 1.53.1 on arm64): same 5/5 exact results, ~2.4 s per clip. Azure F0 never bills over quota, it refuses requests, so guard against Inday going deaf: (1) nothing sent before the wake word, stop streaming at end of speech, max ~15 s per request; (2) on quota-exceeded or no internet, fall back to local Whisper; (3) later (Phase 6) count audio seconds per month in SQLite and show on the health page, warn at 80%. Check usage in portal: Speech resource → Monitoring → Metrics.
- 2026-12-02 (pc): Decision: Azure Speech is Inday's speech-to-text. Same 5 ReSpeaker WAVs, same hint words (Inday, Claude, Corpuz): Azure got all 5 exactly right incl. "Inday, paki-remind mo ako mamaya na mag-grocery", correct language each time, ~2.4 s per clip without streaming; big Whisper 4/5 ("pakiramind"), 7 s on PC CPU; Pi `small` worst and ~10 s. Hint words fixed Whisper's "Hindi"→Inday and Corpus→Corpuz. Config default `stt.engine: azure`; faster-whisper `tiny` stays as offline English fallback. Next: stream audio to Azure while speaking (text ready ~0.5 s after you stop).
- 2026-12-02 (pc): Big Whisper (`large-v3-turbo`, on the PC, same ReSpeaker recordings from the Pi) transcribed all 4 test lines exactly, including Taglish with English words kept ("Hi, alam mo ba kung ano ang weather ngayon?") and my full name (only "Corpuz" became "Corpus", fixable with a hint word). Auto-detect picked `tl` correctly, no hallucinations. Correction after a fair test on identical WAVs: Pi `small` was close on easy lines (one word wrong; English tagged `tl`) but ~9–10 s per clip; on the hard line "Inday, pakiremind mo ako mamaya na mag-grocery" small gave "pa keremain … mag grocery", big gave "Hindi, pakiramind … mag-grocery" (needs hint words for "Inday"). Big is more accurate and the Pi is too slow for conversation, so use a hosted big model. Claude API takes no audio input. Test recordings live in git-ignored `data/test-audio/` (repo is public; never commit voice). Free options considered: hosted big Whisper (e.g. Groq free tier), Azure Speech F0, PC as home server, iPad (no: iPadOS pauses background apps).
- 2026-12-02 (pc): Whisper benchmark on the Pi 5 (int8, 4 threads, 5 s clips, beam 1). English: tiny 1.6 s perfect, base 3.0 s near-perfect, small 8.8 s perfect. Tagalog: tiny/base auto-detect picked Japanese and hallucinated ("ご視聴ありがとうございました" = "thanks for watching"); small auto 9.2 s nearly right; small forced `tl` 5.2 s but worse. Taglish ("pakiremind… mag-grocery"): wrong on every model, 10–18 s. Conclusion: local Whisper is fine for English but too slow and inaccurate for Tagalog/Taglish on the Pi. Names need hints ("Claude" heard as "Clyde").
- 2026-12-02 (pc): Reflashed with 64-bit Raspberry Pi OS (`arm64`); headless setup redone (SSH, SPI/I2C, system packages, repo, venv, `.env`). faster-whisper 1.2.1 + ctranslate2 4.9.1 now install and import on the Pi. Raspberry Pi Connect left off (LAN-only design).
- 2026-12-02 (pc): The preloaded SD card had **32-bit** Raspberry Pi OS (`dpkg --print-architecture` = `armhf`, `getconf LONG_BIT` = 32) with a 64-bit kernel, so `uname`/login show aarch64 and it looked 64-bit. pip then finds no ctranslate2 (faster-whisper) package, and most later libraries (onnxruntime, openWakeWord, OpenCV) are 64-bit only. Decision: reflash with 64-bit Raspberry Pi OS via Imager (hostname `acnc`, user `adrianclaude`, Wi-Fi, SSH preset), then redo setup. Always check `dpkg --print-architecture` = `arm64` on a new Pi.
- 2026-12-02 (pc): Phase 2 step 2 done: `AudioIn`/`AudioOut` interfaces, sounddevice driver (device by name, software volume, mono to N channels) and `python -m companion.audio` record/playback work on the Pi (3 s, peak ~11.5k of 32767, same quality as arecord). ReSpeaker channels 0 and 1 sounded the same, so keep `use_channel: 0`; revisit with background noise / during playback (echo cancellation) in step 6. Next: step 3, faster-whisper speech-to-text.
- 2026-12-02 (pc): Pi needs system packages before `pip install -r requirements.txt`: `sudo apt install -y libportaudio2 libopenblas0`. Pi OS points pip at piwheels, whose numpy links to the system OpenBLAS (error was `libopenblas.so.0: cannot open shared object file`). Put these in the README setup steps.
- 2026-12-02 (pc): Build log & command runbook published (first boot, SSH, brain on the Pi, ReSpeaker tests, cheat sheet, troubleshooting): https://claude.ai/artifact/Vswk7radGdr9oa4KhmXNyB. Keep it updated as steps are done.
- 2026-12-02 (pc): Phase 2 step 1 done: ReSpeaker Lite works for both mic and speaker (open check closed). ALSA name `Lite` (use `plughw:CARD=Lite,DEV=0`, by name not card number); 16 kHz 2-channel recording and playback are clear. It has no mixer controls (`alsamixer` shows none), so volume will be a `config.yaml` setting applied in software by the audio driver.
- 2026-12-02 (pc): The ReSpeaker Lite package has no USB cable and none was ordered. Needs a USB-A to USB-C data cable (not charge-only) to the Pi; using a spare from home. Add it to the BOM so copies for friends include one.
- 2026-12-02 (pc): Inday's brain runs on the Pi: repo cloned to `~/ai-desk-companion` (repo is public, so keep personal details out), venv on Python 3.13.5 (PC is 3.12), `.env` created on the Pi with `chmod 600`, 9/9 tests pass, terminal chat replies with mood/lang tags. Next: Phase 2 (Voice).
- 2026-12-02 (pc): Back on PC from claude.ai chat. Phase 1 done: first boot OK; Control Centre has replaced Raspberry Pi Configuration; SSH, SPI, I2C on (VNC and serial console also on); hostname changed from `inday` to `acnc` (my initials), SSH `adrianclaude@acnc.local`; `/dev/i2c-1` and `/dev/spidev0.0` confirmed. Robot still called Inday. Next: clone repo on the Pi, venv, run the terminal chat.
- 2026-12-02 (pc): Added `/switch-mobile` and `/switch-pc` skills for handing work between the PC and the claude.ai chat (see Sync rules).
- 2026-12-02 (pc): Hardware setup moves to the claude.ai chat. Parts all received; visual check only (each part gets tested properly in its own phase). First boot: preloaded SD card + monitor using the Core Electronics leaflet, with Pi 5 changes: Active Cooler in place of the case step, monitor on HDMI0 (next to USB-C) plugged in before power, 27W PSU, camera/screen/ReSpeaker/servo driver left unplugged. Wizard: Australia/Sydney, Wi-Fi, run updates. Then Raspberry Pi Configuration: hostname `inday`, turn on SSH, SPI, I2C. Next: SSH from the PC to `inday.local`, then clone the repo, set up a venv and run the terminal chat on the Pi.
- 2026-12-02 (pc): Parts from Core Electronics received; ready to start Phase 1 (assemble and boot).
- 2026-12-02 (pc): Persona now lists what Inday can do right now (talk only: no reminders, notes, news/weather, web, or memory between sessions) and must not offer anything else; update the list as features land. [ignore] rule got clear signs (broadcast phrasing, addressed to someone else, one side of a call); works in testing. Phase 2 proper fix: orchestrator tells the brain whether speech came after the wake word or in the follow-up window.
- 2026-11-30 (chat): Users set up and configure Inday from their phone: setup hotspot + QR code on the screen on first boot, then a local web page at `inday.local`, with a pairing code shown on Inday's screen to log in. Added to Architecture and Phase 6.
- 2026-11-30 (chat): Brain must be switchable to other models/providers (e.g. OpenAI, Azure OpenAI, local Ollama) via config, behind one brain interface with per-provider adapters. Claude Haiku stays the default. See Architecture.
- 2026-11-30 (chat): Offline brain is possible on the Pi 5 8GB CPU with a small 1–3B model (Ollama/llama.cpp) as a fallback only; weaker than Claude, slower, weaker Tagalog. AI HAT+ (13 TOPS $124, 26 TOPS $195.23, AI HAT+ 2 $289 at Core) not needed now.
- 2026-11-30 (chat): Future reproducibility: may later make Inday reproducible for friends or retail, possibly smaller. Keep code portable now (hardware drivers behind interfaces, all pins/devices in config, BOM tracked in repo). See "Future miniaturisation and reproducibility" section.
- 2026-11-29 (chat): Screen must stay swappable (e.g. a rectangular or square SPI LCD later). Face code draws in screen-independent units from config (width, height, shape) and talks to the display through a driver interface, so only the driver changes.
- 2026-11-29 (chat): Size reference: Eilik-sized (about 11 x 10.5 x 13 cm) is realistic with the Pi 5 in the body; the smaller Eiliko charm-bot size is too tiny for a Pi 5. Our own design, not a copy.
- 2026-11-29 (chat): Touch reactions: Inday should know when it's touched and show cute expressions when tapped. Use the round LCD's built-in touch (tap, double tap, long press, swipe) first; later add petting: a capacitive touch sensor under the top of the head shell (PiicoDev Capacitive Touch Sensor, 3 pads, A$7.35, chains onto the existing PiicoDev cable) so Inday can tell a pat from a stroke and its direction; MPR121 (12 pads) if we want more of the shell touch-sensitive.
- 2026-11-29 (chat): Look and feel goal: a cute cube-style desk robot like the M5Stack Stack-chan video (boxy head with the screen as the face, kawaii eyes, blush marks and a heart, sitting on a small swivel base). Not an exact copy: mainly that small, compact size. Plan: small head (screen + camera) on the pan-tilt, with the Pi 5, ReSpeaker and servo driver hidden in the base; face design must be our own.
- 2026-11-29 (pc): Persona draft in `prompts/inday-persona.md`: humour level and Taglish approved. Still open: boundaries (topics Inday should never joke about, things it must always or never do), which Claude is thinking about.
- 2026-11-29 (pc): Call me Claude (not Adrian), pronouns he/him. Inday's persona says "Claude" means its owner, never the AI model it runs on.
- 2026-11-28 (pc): Face recognition: only Adrian enrolled for now; everyone else gets a generic greeting; more people can opt in later.
- 2026-11-28 (pc): Voice is hybrid: Piper (offline) for English, Azure Speech fil-PH neural voice for Tagalog/Taglish, Piper as offline fallback.
- 2026-11-28 (pc): Personality: witty assistant. Dry humour, efficient, helpful first; English by default, Taglish when the mood is casual.
- 2026-11-28 (pc): Robot name is Inday; wake word "hey Inday" (custom openWakeWord model, trained in Phase 2; built-in "hey jarvis" for testing until then).
- 2026-11-28 (pc): Drafted design blueprint (architecture, wiring, states, events, phases): https://claude.ai/artifact/6TD4z1KFNThtrRFBVnHewJ
- 2026-11-28 (chat): Set up this repo as the shared notes between the mobile chat and Claude Code on the PC.
- 2026-11-28 (chat): Parts ordered from Core Electronics, AusPost Express. Fusion HAT+ and AI HAT+ not needed for now.
- 2026-11-28 (chat): Keep the standard Camera Module 3 (not NoIR); in the dark, fall back to voice recognition.
- 2026-11-28 (chat): Build as a desk companion first; enclosure (3D print by a friend) should leave room for a future X1200 battery board.

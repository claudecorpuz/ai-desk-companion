# July: parts list (bill of materials)

Parts for July, a Raspberry Pi 5 desk companion robot. Prices are in AUD. "—" means the price, code or supplier was not recorded.

## 1. Core build

Ordered from Core Electronics (coreelectronics.com.au) in Nov 2026. Total A$583.54 including Express shipping. Individual prices were not recorded.

| Part | Supplier | Code | Qty | Price (AUD) | Notes |
|---|---|---|---|---|---|
| Raspberry Pi 5 8GB | Core Electronics | — | 1 | — | The brain. Runs the whole app. |
| Official Raspberry Pi 27W USB-C power supply | Core Electronics | — | 1 | — | Powers the Pi. |
| 64GB microSD card (Pi OS preloaded) | Core Electronics | — | 1 | — | Came with 32-bit OS. Reflash with 64-bit Raspberry Pi OS using Imager. Check `dpkg --print-architecture` shows `arm64`. |
| Raspberry Pi Active Cooler | Core Electronics | — | 1 | — | Fan and heatsink for the Pi 5. |
| micro-HDMI cable | Core Electronics | — | 1 | — | First boot only (monitor). |
| ReSpeaker Lite USB 2-Mic Array (No ESP32 version) | Core Electronics | — | 1 | — | Microphone and speaker output, with echo cancellation. |
| Mono Enclosed Speaker 4R 5W | Core Electronics | — | 1 | — | Plugs into the ReSpeaker. |
| Waveshare 1.28" Round LCD with Touch, 240x240 | Core Electronics | — | 1 | — | GC9A01 screen (SPI) plus CST816 touch chip (I2C). The chip is really a CST816T. |
| 20 cm female-female jumper wires | Core Electronics | — | 1 set | — | Screen wiring. |
| Mini Pan-Tilt Kit with micro servos | Core Electronics | — | 1 | — | Head movement. |
| PiicoDev Servo Driver (4 channel) | Core Electronics | — | 1 | — | PCA9685 chip, I2C address 0x44. Its channels 1 to 4 are chip outputs 3 to 0. |
| PiicoDev Adapter for Raspberry Pi | Core Electronics | — | 1 | — | Breakout from the Pi to the PiicoDev cable. |
| PiicoDev cable | Core Electronics | — | 1 | — | Connects the adapter to the servo driver. |
| Raspberry Pi 4 15.3W USB-C power supply | Core Electronics | — | 1 | — | Powers the servos through the servo driver's USB-C port. |
| Raspberry Pi Camera Module 3 (standard, not NoIR) | Core Electronics | — | 1 | — | Includes the 200 mm Pi 5 camera cable. |
| Spare Pi 5 camera FPC cable | Core Electronics | — | 1 | — | Spare. |

## 2. Not in the order, but needed

| Part | Supplier | Code | Qty | Price (AUD) | Notes |
|---|---|---|---|---|---|
| USB-A to USB-C data cable (not charge-only) | Spare from home | — | 1 | — | Connects the ReSpeaker to the Pi. The ReSpeaker box has no cable. Short (30 cm or less) suits the enclosure. Anyone building a copy must buy one. |

## 3. Wiring extras (Phase 4, head)

Ordered from Jaycar in Dec 2026.

| Part | Supplier | Code | Qty | Price (AUD) | Notes |
|---|---|---|---|---|---|
| Mini breadboard, 300 holes | Jaycar | PB8832 | 1 | — | Joins the Pi's 3.3V, GND, SDA and SCL pins to the PiicoDev Adapter. |
| 150 mm plug-to-socket jumpers | Jaycar | WC6028 | 1 pack (40) | — | Wiring between the breadboard and the parts. |
| 40 pin male header strip | Jaycar | HM3212 | 1 | — | Four single pins in the breadboard rows act as pins for the male/female leads to the PiicoDev Adapter. |
| Third hand with 4 clips | Jaycar | TH1981 | 1 | 15.50 | Holds parts while soldering or testing. Jaws are bare metal: tape them. |
| Nitto insulation tape, white | Jaycar | NM2807 | 1 | 3.95 | Also used for wire labels. |

## 4. Later and optional (not bought)

| Part | Supplier | Code | Qty | Price (AUD) | Notes |
|---|---|---|---|---|---|
| Geekworm X1200 UPS board and 2 x 18650 cells | — | — | 1 | — | Portable battery under the Pi. Planned for later. |
| PiicoDev Capacitive Touch Sensor | — | — | 1 | 7.35 | Head petting (3 pads). Chains onto the PiicoDev cable. |
| Raspberry Pi AI HAT+ | — | — | — | — | Not needed now. |
| 300 mm Pi 5 camera cable | — | — | 1 | — | Optional, for a longer camera run. |
| Multimeter | — | — | 1 | — | Optional, for checking wiring. |
| M2 / M2.5 nylon standoff kit | — | — | 1 | — | Buy when the test bracket is printed. |
| 3D-printed enclosure | Printed by a friend | — | 1 | — | STL files will go in this repo. |

## Notes

- Prices are what was paid in 2026 and will change.
- Pins and devices for all of this are set in `config.yaml`, not hard-coded.
- Wiring is in `hardware/screen-wiring.html` (screen) and `hardware/head-wiring.md` (servos).

# July: head wiring and setup (pan-tilt servos)

This note covers the head of July: the two servos that turn and tilt the head, the servo board, and the wiring to the Raspberry Pi 5. Do the steps in order.

## Parts

- Mini Pan-Tilt Kit with 2 micro servos
- PiicoDev Servo Driver, 4 channel (a PCA9685 chip, I2C address 0x44)
- PiicoDev Adapter for Raspberry Pi
- PiicoDev cable (adapter to servo driver)
- Mini breadboard
- Male-to-female jumper leads (Pi and screen to breadboard)
- Male header pins (to act as pins in the breadboard)
- Separate Pi 4 15.3 W USB-C power supply (for the servos only)

## Why a breadboard

The round screen uses 12 wires on Pi pins 1 to 13. That leaves no room for the PiicoDev Adapter on the header. So the adapter sits off the Pi, and the breadboard joins the screen's touch wires and the adapter's I2C wires.

The servo driver shares I2C bus 1 with the screen's touch chip:

- Touch chip: address 0x15
- Servo driver: address 0x44

The two addresses do not clash, so no change to `config.txt` is needed.

Backup plan, if the shared bus causes trouble: use I2C bus 0 on Pi pins 27 and 28.

## Wiring

Power off the Pi before you wire anything.

| From | To | Notes |
|------|----|-------|
| Pi pin 17 (3.3 V) | Breadboard power rail | Powers the adapter |
| Pi pin 9 (GND) | Breadboard ground rail | Common ground |
| Pi pin 3 (GPIO2, SDA) | Breadboard row 10 | Touch chip TP_SDA also goes here |
| Pi pin 5 (GPIO3, SCL) | Breadboard row 20 | Touch chip TP_SCL also goes here |
| Breadboard row 10 | Adapter SDA socket | Male header pin in the row acts as the pin for the lead |
| Breadboard row 20 | Adapter SCL socket | As above |
| Adapter | Servo driver | Plain PiicoDev cable |

Check the printed labels on the PiicoDev Adapter before you connect the SDA and SCL leads. The socket positions can differ between boards.

Add wires in small batches. After each batch, check the pins against the table. Check pins 1, 6, 9 and 17 before you power on. A wire one pin off can short 3.3 V and cause the Pi's power chip to cut out. If that happens, unplug everything and wait about 5 minutes.

### Servo power

The servos get their own power from a Pi 4 15.3 W USB-C supply, plugged into the servo driver's USB-C port.

Never power the servos from the Pi. Servos draw current in short bursts, and that can brown out the Pi.

The green LED on the servo driver is its power light. If it is off, check the servo supply.

## Servo channels

The printed channels on the servo board are 1 to 4. The chip underneath numbers them the other way round. The board's channel 1 is chip output 3, and so on. This is easy to get wrong.

The code already handles the reversal. The configuration uses the printed numbers:

- Pan (left and right): channel 1
- Tilt (up and down, or lean in roll mode): channel 2

If a servo does not move, or moves the wrong one, run:

```
python -m companion.head find
```

This wiggles each chip output in turn, so you can see which servo is on which channel.

## Checks before you move anything

Run these on the Pi with the servo supply on and the Pi powered:

```
i2cdetect -y 1
```

You should see:

- `44`: the servo driver
- `70`: the PCA9685 all-call address. This is normal.
- `15`: the touch chip. It only shows while the screen is being touched. The chip sleeps when untouched, so it can be missing.

Then run:

```
python -m companion.head info
```

This should find the board.

## Setup order

1. Wire the breadboard, adapter and servo driver (power off).
2. Power on. Run `i2cdetect -y 1` and `head info`. Check that the board shows at 0x44.
3. Run `python -m companion.head center`. This sets both servos to 90 degrees.
4. Power off. Fit the servo arms, with the servos at 90 degrees. Do this before you power on again, so the arms start straight.
5. Power on. Run `python -m companion.head calibrate`.
   - Keys: `a` and `d` move 1 degree, `A` and `D` move 5 degrees, Enter saves, `q` quits.
   - Just press Enter if the servo is already straight.
   - The tool writes the centre, safe minimum and maximum, and `invert` into `config.yaml`.
6. Run `python -m companion.head demo` to see smooth movement.

## Calibrated values (December 2026)

These are the values in `config.yaml` at the time of writing:

| Axis | Centre | Safe range | Notes |
|------|--------|------------|-------|
| Pan | 90 | 45 to 135 | Full left-right range |
| Tilt | 90 | 80 to 100 | About 10 degrees either way |

The tilt range is small because the pan-tilt frame limits it. A printed bracket with a wider frame should allow about 20 degrees either way. Re-run calibrate after you change the bracket.

## Roll mode (option E)

July's design uses a sideways lean instead of a nod. The tilt bracket is turned 90 degrees on the pan servo, so the head leans to one side.

Set this in `config.yaml`:

```yaml
head:
  tilt_mode: roll    # nod = up and down; roll = sideways lean
```

In roll mode:

- Positive tilt means a lean to July's right.
- The calibrate tool asks "lean to HIS right?". Answer from July's point of view, not yours.
- Glances and camera following use only pan.
- The camera picture tilts with the head. The vision code must turn the picture back by the same angle.

## Troubleshooting

| Problem | What to check |
|---------|---------------|
| Servos do not move | Run `head find`. Check the channels. Check the servo supply and the green LED. |
| Board not found at 0x44 | Check SDA and SCL wires (pins 3 and 5), the rows, and the adapter's socket labels. Run `i2cdetect -y 1`. |
| Servos jitter or feel weak | Check the servo power supply (the Pi 4 supply into the driver), not the Pi. |
| Touch reads fail with `Errno 121` | The bus is shared. The code retries three times. This is usually harmless. If it is frequent, check the breadboard connections. |
| Head moves the wrong way | Run `calibrate` again and answer the direction question, or set `invert: true` for that axis. |
| Screen flickers or the Pi shuts down after wiring | Power off at once. Check pins 1, 6, 9 and 17 for shorts. Wait about 5 minutes. |

## Notes

- The servos relax (go limp) after 2 seconds still. This stops humming and heat. Set `relax_after_s` to 0 to hold position.
- Speed, nods, wiggles and sleepy droop are set in the `head:` section of `config.yaml`.

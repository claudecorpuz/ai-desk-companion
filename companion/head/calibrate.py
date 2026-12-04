"""Find each servo's real centre, safe limits and direction, and save them in config.yaml.

  python -m companion.head calibrate

For each axis (pan, then tilt), with single key presses:
  a / d   nudge 1 degree down / up        A / D   nudge 5 degrees
  Enter   accept this position            q       stop (nothing is saved)

1. Centre: nudge until pan faces straight ahead (tilt: level), Enter.
2. Lowest safe angle: nudge one way until just before anything strains, rubs or pulls a
   cable, Enter. 3. Same the other way.
4. Direction: it turns a little and asks whether July turned to HIS right (tilt: looked up).
Then it shows old -> new and asks before writing only those lines of config.yaml.
"""
import re
import sys
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

from companion.config import HeadConfig, ServoConfig
from companion.head.servo_math import angle_to_pulse_us
from companion.head.servos import Servos

NUDGES = {"a": -1.0, "d": 1.0, "A": -5.0, "D": 5.0}
ENTER = {"\r", "\n"}
QUIT = {"q", "Q", "\x03", "\x1b"}  # q, Ctrl+C, Esc
DIRECTION_TEST_DEG = 10.0
FAR_FROM_MIDDLE_DEG = 25.0  # the arms are fitted at 90 degrees, so a centre this far off is suspicious
MIN_ROOM_DEG = 10.0         # a centre closer than this to a limit can barely move that way


class Cancelled(Exception):
    pass


@dataclass
class Result:
    center_deg: float
    min_deg: float
    max_deg: float
    invert: bool


# --- reading single key presses (no Enter needed) ---------------------------------------

def keys() -> Iterator[str]:
    """Yield key presses one at a time. Windows has msvcrt for this; Linux and SSH need the
    terminal switched to 'cbreak' mode (and switched back afterwards, or it stays odd)."""
    if sys.platform == "win32":
        import msvcrt

        while True:
            yield msvcrt.getwch()
    else:
        import termios
        import tty

        fd = sys.stdin.fileno()
        saved = termios.tcgetattr(fd)
        try:
            tty.setcbreak(fd)
            while True:
                yield sys.stdin.read(1)
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, saved)


# --- the walk-through ----------------------------------------------------------------------

class Calibrator:
    def __init__(self, servos: Servos, key_presses: Iterator[str],
                 ask: Callable[[str], bool], say: Callable[[str], None] | None = None):
        self.servos, self.keys, self.ask = servos, key_presses, ask
        self.say = say or (lambda text: print(text, end="", flush=True))

    def _move(self, axis: ServoConfig, deg: float) -> None:
        pulse = angle_to_pulse_us(deg, axis.min_us, axis.max_us, axis.range_deg)
        self.servos.set_pulse(axis.channel, pulse)
        self.say(f"\r  servo {deg:5.1f} deg ({pulse:4.0f} us)   ")

    def _nudge_to(self, axis: ServoConfig, start: float, low: float, high: float) -> float:
        """Let the user nudge between low and high with the keys; returns where Enter was pressed."""
        deg = start
        self._move(axis, deg)
        for key in self.keys:
            if key in QUIT:
                raise Cancelled
            if key in ENTER:
                self.say("\n")
                return deg
            if key in NUDGES:
                deg = min(max(deg + NUDGES[key], low), high)
                self._move(axis, deg)
        raise Cancelled  # ran out of keys (only happens in tests)

    def axis(self, name: str, axis: ServoConfig) -> Result:
        top = axis.range_deg
        ahead = ("faces straight ahead" if name == "pan" else
                 "is upright, not leaning" if self.tilt_mode == "roll" else "is level")
        self.say(f"\n== {name} (channel {axis.channel}) ==\n")
        self.say(f"1. Centre. If July already {ahead}, just press Enter. Otherwise nudge a few "
                 f"degrees until he does. (Don't look for the ends yet: that's steps 2 and 3.)\n")
        center = self._nudge_to(axis, axis.center_deg, 0, top)

        self.say("2. Nudge DOWN (a / A) to the lowest safe angle: stop just before anything "
                 "strains, rubs or pulls a cable. Enter.\n")
        low = self._nudge_to(axis, center, 0, center)
        self._move(axis, center)
        self.say("\n3. Now UP (d / D) to the highest safe angle. Enter.\n")
        high = self._nudge_to(axis, center, center, top)

        self.say("4. Direction check.\n")
        self._move(axis, center)
        time.sleep(0.3)
        test = min(center + DIRECTION_TEST_DEG, high)
        self._move(axis, test)
        if name == "pan":
            question = "Did July turn to HIS right (your left)?"
        elif self.tilt_mode == "roll":
            question = "Did July lean his head to HIS right (your left)?"
        else:
            question = "Did July look UP?"
        invert = not self.ask(f"\n   {question}")
        self._move(axis, center)
        time.sleep(0.3)
        self.servos.relax(axis.channel)
        self.say("\n")
        return Result(center, low, high, invert)

    tilt_mode = "nod"

    def run(self, config: HeadConfig) -> dict[str, Result]:
        self.tilt_mode = config.tilt_mode
        return {"pan": self.axis("pan", config.pan), "tilt": self.axis("tilt", config.tilt)}


# --- writing config.yaml without losing its comments ----------------------------------

def _fmt(value: float | bool) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return f"{value:g}"


def update_head_yaml(text: str, results: dict[str, Result]) -> str:
    """Change only the calibrated numbers under head: -> pan: / tilt:, keeping every comment
    and the layout. (PyYAML would rewrite the whole file and drop the comments.)"""
    lines = text.splitlines(keepends=True)
    section = axis = None
    for i, line in enumerate(lines):
        if re.match(r"^\S", line):                      # a top-level key, e.g. "head:"
            section = line.split(":")[0].strip()
            axis = None
            continue
        if section != "head":
            continue
        m = re.match(r"^  (\w+):", line)                # e.g. "  pan:"
        if m:
            axis = m.group(1) if m.group(1) in results else None
            continue
        m = re.match(r"^(    )(center_deg|min_deg|max_deg|invert)(:\s*)(\S+)(.*)$", line.rstrip("\r\n"))
        if axis and m:
            indent, key, sep, _, rest = m.groups()
            ending = line[len(line.rstrip("\r\n")):]
            lines[i] = f"{indent}{key}{sep}{_fmt(getattr(results[axis], key))}{rest}{ending}"
    return "".join(lines)


def warnings(results: dict[str, Result], middle: float = 90.0) -> list[str]:
    """Signs that a step was answered by mistake, e.g. the centre moved to a limit."""
    found = []
    for name, r in results.items():
        if abs(r.center_deg - middle) > FAR_FROM_MIDDLE_DEG:
            found.append(f"{name}: centre {r.center_deg:g} is far from {middle:g}, where the arm was "
                         f"fitted. Step 1 only straightens the head; it doesn't look for the ends.")
        if r.center_deg - r.min_deg < MIN_ROOM_DEG or r.max_deg - r.center_deg < MIN_ROOM_DEG:
            found.append(f"{name}: centre {r.center_deg:g} is (almost) at a limit "
                         f"({r.min_deg:g}..{r.max_deg:g}), so July could barely move one way.")
    return found


def summary(config: HeadConfig, results: dict[str, Result]) -> str:
    rows = []
    for name, result in results.items():
        old: ServoConfig = getattr(config, name)
        for key in ("center_deg", "min_deg", "max_deg", "invert"):
            before, after = getattr(old, key), getattr(result, key)
            mark = "" if before == after else "   <- changed"
            rows.append(f"  {name}.{key:<11} {_fmt(before):>6} -> {_fmt(after):<6}{mark}")
    return "\n".join(rows)


def calibrate(servos: Servos, config: HeadConfig, config_path: Path) -> None:
    def ask(question: str) -> bool:
        return input(f"{question} [y/n] ").strip().lower().startswith("y")

    print(__doc__.split("\n\n", 1)[1])
    try:
        results = Calibrator(servos, keys(), ask).run(config)
    except Cancelled:
        print("\nStopped. Nothing saved.")
        return
    print("\nNew settings:\n" + summary(config, results))
    problems = warnings(results)
    if problems:
        print("\nThese look like a mistake (answer n and run calibrate again):")
        for problem in problems:
            print("  - " + problem)
    if not ask(f"Save these to {config_path}?"):
        print("Not saved.")
        return
    text = config_path.read_text(encoding="utf-8")
    config_path.write_text(update_head_yaml(text, results), encoding="utf-8", newline="")
    print("Saved. Try them: python -m companion.head demo")

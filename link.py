"""The badge's REPL on two pins of a hexpansion port.

The firmware already runs a REPL on the chip's serial port 0, beside the USB one, but on pins
that aren't brought out. This moves it. Errors, print and the messages of a crash come out
there, whatever USB is doing.
"""

import time

import machine

BAUD = 115200
TX, RX = 43, 44  # where serial port 0 is after a restart
PINS = {1: (39, 40), 2: (35, 36), 3: (34, 33), 4: (11, 14), 5: (18, 16), 6: (3, 4)}  # HS_F, HS_G
NO_DRIVER = 0x103  # ESP_ERR_INVALID_STATE
ENOENT = 2

# The ESP32-S3's pin switch: what goes out on pin 0 (and 4 on for each pin after it), and where
# serial port 0's input, signal 12, comes from.
OUT, IN, SIGNAL, SWITCHED = 0x60004554, 0x60004184, 12, 0x80

BOOT = "/boot.py"
START, END = "# serial link: start", "# serial link: end"
LINES = """
import machine
try:
    machine.Pin(%d, machine.Pin.IN, machine.Pin.PULL_UP)
    machine.UART(0, tx=%d, rx=%d)
except OSError:
    pass  # expected: see link.py in the Serial link app
"""


def _move(tx, rx):
    # Without the pull-up, noise on a loose wire could type into the REPL, Ctrl-C included.
    machine.Pin(rx, machine.Pin.IN, machine.Pin.PULL_UP)
    try:
        machine.UART(0, tx=tx, rx=rx)
    except OSError as e:
        # MicroPython moves the pins, then asks for a setting that the REPL's port hasn't got.
        if abs(e.args[0]) != NO_DRIVER:
            raise


def order(n, swapped):
    """The pins the badge sends and receives on: HS_F and HS_G, or the other way round."""
    f, g = PINS[n]
    return (g, f) if swapped else (f, g)


def where():
    """(port, swapped) if the REPL is on a port, or None. Asks the chip, so it is right after a
    restart too."""
    source = machine.mem32[IN]
    for n in PINS:
        for swapped in (False, True):
            tx, rx = order(n, swapped)
            if source & (SWITCHED | 0x3F) == SWITCHED | rx and machine.mem32[OUT + 4 * tx] & 0x1FF == SIGNAL:
                return n, swapped
    return None


def port():
    at = where()
    return at[0] if at else None


def start(n, swapped=False):
    if where() not in (None, (n, swapped)):
        stop()
    _move(*order(n, swapped))
    if where() != (n, swapped):
        raise OSError("the pins didn't move")


def look(n):
    """Which of the port's pins are held high, as (HS_F, HS_G). A serial adapter holds its TX
    high when it has nothing to send. This drives neither pin, and leaves the link off."""
    if port():
        stop()
    pins = [machine.Pin(p, machine.Pin.IN, machine.Pin.PULL_DOWN) for p in PINS[n]]
    high = [0, 0]
    for _ in range(20):
        time.sleep_ms(1)
        for i, pin in enumerate(pins):
            high[i] += pin.value()
    for p in PINS[n]:
        machine.Pin(p, machine.Pin.IN, None)
    return high[0] >= 5, high[1] >= 5  # not all 20: it may be sending


class Listen:
    """Both pins held high: count which one moves when somebody types on the other side."""

    def __init__(self, n):
        self.moved = [0, 0]
        self.pins = [machine.Pin(p, machine.Pin.IN, machine.Pin.PULL_UP) for p in PINS[n]]
        for pin, seen in zip(self.pins, (self._f, self._g)):
            pin.irq(seen, machine.Pin.IRQ_FALLING)

    def _f(self, pin):
        self.moved[0] += 1

    def _g(self, pin):
        self.moved[1] += 1

    def swapped(self):
        """True if the other side sends on HS_F, False if on HS_G, None if not known yet."""
        f, g = self.moved
        if max(f, g) < 4 or max(f, g) < 3 * min(f, g):  # one wire can disturb the other
            return None
        return f > g

    def close(self):
        for pin in self.pins:
            pin.irq(None)


def stop():
    n = port()
    time.sleep_ms(12)  # as long as the 128 bytes it may still be sending take
    _move(TX, RX)
    if n:
        for pin in PINS[n]:
            machine.Pin(pin, machine.Pin.IN, None)


# ---- at start-up, by a few lines in boot.py ------------------------------

def _read():
    try:
        with open(BOOT) as f:
            return f.read()
    except OSError as e:
        if e.args[0] != ENOENT:
            raise  # it is there: don't let it be written over
        return ""


def _split(text):
    """boot.py without our lines, and our lines or None. ValueError if they were cut short."""
    if START not in text:
        return text, None
    before, rest = text.split(START, 1)
    if END not in rest:
        raise ValueError("odd lines in boot.py")
    ours, after = rest.split(END, 1)
    return before + (after[1:] if after.startswith("\n") else after), ours


def boot_port():
    """The port boot.py puts the REPL on, or None."""
    ours = _split(_read())[1]
    for n in PINS:
        for swapped in (False, True):
            if ours and "tx=%d, rx=%d" % order(n, swapped) in ours:
                return n
    return None


def set_boot(n, swapped=False):
    """Have boot.py put the REPL on port n, or not if None. The rest of it stays as it is."""
    old = _read()
    text = _split(old)[0]
    if n:
        tx, rx = order(n, swapped)
        if text and not text.endswith("\n"):
            text += "\n"
        text += START + LINES % (rx, tx, rx) + END + "\n"
    if text != old:
        with open(BOOT, "w") as f:
            f.write(text)

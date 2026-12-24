"""The badge's REPL on two pins of a hexpansion port.

The firmware already runs a REPL on the chip's serial port 0, beside the USB one, but on pins
that aren't brought out. This moves it. Errors, print and the messages of a crash come out
there, whatever USB is doing.
"""

import machine

BAUD = 115200
TX, RX = 43, 44  # where serial port 0 is after a restart
PINS = {1: (39, 40), 2: (35, 36), 3: (34, 33), 4: (11, 14), 5: (18, 16), 6: (3, 4)}  # HS_F, HS_G
NO_DRIVER = 0x103  # ESP_ERR_INVALID_STATE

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


def port():
    """The port the REPL is on, or None. Asks the chip, so it is right after a restart too."""
    source = machine.mem32[IN]
    for n, (tx, rx) in PINS.items():
        if source & (SWITCHED | 0x3F) == SWITCHED | rx and machine.mem32[OUT + 4 * tx] & 0x1FF == SIGNAL:
            return n
    return None


def start(n):
    if port() not in (None, n):
        stop()
    _move(*PINS[n])
    if port() != n:
        raise OSError("the pins didn't move")


def stop():
    n = port()
    _move(TX, RX)
    if n:
        for pin in PINS[n]:
            machine.Pin(pin, machine.Pin.IN, None)


# ---- at start-up, by a few lines in boot.py ------------------------------

def _read():
    try:
        with open(BOOT) as f:
            return f.read()
    except OSError:
        return ""


def _split(text):
    """boot.py without our lines, and our lines or None. ValueError if they were cut short."""
    if START not in text:
        return text, None
    before, rest = text.split(START, 1)
    if END not in rest:
        raise ValueError("odd lines in boot.py")
    ours, after = rest.split(END, 1)
    return before + after.lstrip("\n"), ours


def boot_port():
    """The port boot.py puts the REPL on, or None."""
    ours = _split(_read())[1]
    for n, (tx, rx) in PINS.items():
        if ours and "tx=%d, rx=%d" % (tx, rx) in ours:
            return n
    return None


def set_boot(n):
    """Have boot.py put the REPL on port n, or not if None. The rest of it stays as it is."""
    old = _read()
    text = _split(old)[0]
    if n:
        tx, rx = PINS[n]
        if text and not text.endswith("\n"):
            text += "\n"
        text += START + LINES % (rx, tx, rx) + END + "\n"
    if text != old:
        with open(BOOT, "w") as f:
            f.write(text)

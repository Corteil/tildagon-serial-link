"""python3 tests/test_serial_link.py, or micropython: with stand-ins for the badge."""

import sys
import time

HERE = __file__.rsplit("/", 1)[0] if "/" in __file__ else "."


class Module:
    pass


def module(name, **what):
    m = Module()
    for k, v in what.items():
        setattr(m, k, v)
    sys.modules[name] = m
    if "." in name:
        setattr(sys.modules[name.rsplit(".", 1)[0]], name.rsplit(".", 1)[1], m)
    return m


OUT, IN = 0x60004554, 0x60004184
now = [10000]
mem, pins, seen = {}, {}, {}
code = [-0x103]


def restart():
    mem.clear()
    pins.clear()
    mem[IN] = 0
    for n in range(49):
        mem[OUT + 4 * n] = 0x100


class Pin:
    IN, PULL_UP = 1, 2

    def __init__(self, n, mode, pull):
        pins[n] = pull


def UART(n, tx, rx):
    """As the firmware does: the pins move, then it fails."""
    assert n == 0
    if code[0] != -1:
        if tx == 43:  # these have a way of their own, past the switch
            mem[IN] = 0x38
        else:
            mem[OUT + 4 * tx], mem[IN] = 12, 0x80 | rx
    raise OSError(code[0], "ESP_ERR")


class I2C:
    def __init__(self, n):
        self.n = n

    def scan(self):
        return seen.get(self.n, [])


class App:
    def __init__(self):
        self.gone = 0

    def minimise(self):
        self.gone += 1


class Button:
    def __init__(self, name):
        self.name = name

    def __contains__(self, other):
        return other is self


class Event:
    def __init__(self, button):
        self.button = button


TYPES = {n: Button(n) for n in ("CANCEL", "CONFIRM", "LEFT", "RIGHT", "UP", "DOWN")}
store = {}
clock = Module()
clock.ticks_ms = lambda: now[0]
clock.ticks_diff = lambda a, b: a - b
clock.ticks_add = lambda a, b: a + b
module("machine", Pin=Pin, UART=UART, I2C=I2C, mem32=mem)
module("settings", get=store.get, set=store.__setitem__, save=lambda: None)
module("app", App=App)
module("events")
module("events.input", BUTTON_TYPES=TYPES, ButtonDownEvent=Event)
module("system")
module("system.eventbus", eventbus=module("bus", on=lambda *a: None))
# The app as a package, whatever this folder is called
package = module("serial_link", __name__="serial_link", __spec__=None)
package.__path__ = HERE + "/.." if sys.implementation.name == "micropython" else [HERE + "/.."]
from serial_link import app as A, link  # noqa: E402

A.time = clock
link.BOOT = "/tmp/serial_link_boot.py"


def boot(text=None):
    if text is not None:
        with open(link.BOOT, "w") as f:
            f.write(text)
    with open(link.BOOT) as f:
        return f.read()


def fresh():
    a = A.SerialLinkApp()
    a.update(0)
    now[0] += 1000
    a.updated = now[0]
    return a


def press(a, *names):
    for name in names:
        now[0] += 100
        a.update(0)
        a._down(Event(TYPES[name]))


def test_moving_it_and_back():
    restart()
    assert link.port() is None
    for n, (tx, rx) in link.PINS.items():
        link.start(n)
        assert link.port() == n and pins[rx] == Pin.PULL_UP
    link.stop()
    assert link.port() is None and pins[4] is None and pins[3] is None
    link.start(1)
    mem[OUT + 4 * 39] = 0x100  # another app took the pin
    assert link.port() is None


def test_the_test_line():
    restart()
    a = fresh()
    press(a, "UP", "CONFIRM")
    assert a.said == "Link is off: sent to USB only"
    press(a, "DOWN", "CONFIRM", "UP", "CONFIRM")
    assert a.said == "Test 2 sent"


def test_a_real_failure_is_told():
    restart()
    code[0] = -1
    try:
        a = fresh()
        press(a, "CONFIRM")
        assert a.error and not a.on, a.error
    finally:
        code[0] = -0x103


def test_the_app():
    restart()
    boot("# mine\nx = 1")
    a = fresh()
    press(a, "DOWN", "DOWN", "CONFIRM")
    assert a.error == "Switch the link on first" and boot() == "# mine\nx = 1"
    press(a, "UP", "UP", "CONFIRM")
    assert (a.on, a.said) == (1, "On")
    press(a, "DOWN", "DOWN", "CONFIRM")
    assert a.boot == 1 and boot().startswith("# mine\nx = 1\n# serial link: start\n")
    restart()  # and what boot.py does then
    exec(boot(), {})
    assert link.port() == 1 and pins[40] == Pin.PULL_UP
    a = fresh()
    assert a.on == a.boot == 1
    press(a, "DOWN", "DOWN", "CONFIRM")
    assert boot() == "# mine\nx = 1\n" and a.boot is None
    press(a, "CONFIRM", "UP", "RIGHT")  # another port: all off
    assert (a.port, a.on, a.boot, link.port()) == (2, None, None, None) and boot() == "# mine\nx = 1\n"
    assert store["serial_link_port"] == 2 and fresh().port == 2
    press(a, "LEFT", "LEFT")
    assert a.port == 6
    press(a, "CANCEL")
    assert a.gone == 1


def test_a_port_in_use():
    restart()
    boot("")
    store.clear()
    seen[1] = [0x50, 0x6A]
    a = fresh()
    press(a, "CONFIRM")
    assert a.error == "Port 1 is in use. C: use it" and not a.on
    press(a, "DOWN", "UP", "CONFIRM")  # not straight away: it asks again
    assert not a.on
    press(a, "CONFIRM")
    assert a.on == 1
    seen.clear()


def test_a_held_c_does_nothing():
    restart()
    a = A.SerialLinkApp()
    for _ in range(12):
        now[0] += 200
        a.update(0)
        a._down(Event(TYPES["CONFIRM"]))
    assert not a.on
    now[0] += 600
    a.update(0)
    a._down(Event(TYPES["CONFIRM"]))
    assert a.on == 1


def test_odd_lines_in_boot_are_left_alone():
    restart()
    text = "a = 1\n# serial link: start\nsomeone cut the rest"
    boot(text)
    a = fresh()
    assert a.error == "odd lines in boot.py"
    press(a, "CONFIRM", "DOWN", "DOWN", "CONFIRM")
    assert boot() == text and a.error == "odd lines in boot.py"


class Ctx:
    CENTER = LEFT = RIGHT = MIDDLE = 0

    def __init__(self):
        self.words = []

    def __getattr__(self, name):
        def call(*args):
            if name == "text":
                self.words.append(args[0])
            return self
        return call


def test_drawing():
    restart()
    a = fresh()
    for error in ("", "x" * 90):
        a.error = error
        c = Ctx()
        a.draw(c)
        assert "Serial link" in c.words and max(len(w) for w in c.words) <= 32


failed = 0
for name, test in sorted(globals().items()):
    if name.startswith("test_"):
        try:
            test()
            print("ok  ", name)
        except Exception as e:
            failed += 1
            print("FAIL", name)
            if hasattr(sys, "print_exception"):
                sys.print_exception(e)
            else:
                import traceback
                traceback.print_exc()
print("%d FAILED" % failed if failed else "ALL OK")
sys.exit(1 if failed else 0)

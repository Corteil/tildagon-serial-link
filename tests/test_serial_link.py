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
high, irqs = set(), {}  # the pins the probe holds high


def restart():
    store.clear()
    mem.clear()
    pins.clear()
    irqs.clear()
    high.clear()
    high.update(g for f, g in ((39, 40), (35, 36), (34, 33), (11, 14), (18, 16), (3, 4)))
    mem[IN] = mem[portled.SENT] = mem[portled.RECEIVED] = 0
    for n in range(49):
        mem[OUT + 4 * n] = 0x100


class Pin:
    IN, PULL_UP, PULL_DOWN, IRQ_FALLING = 1, 2, 3, 4

    def __init__(self, n, mode, pull):
        self.n = n
        pins[n] = pull
        assert mem[OUT + 4 * n] != 12 or mem[IN] == 0x38 or pull == Pin.PULL_UP or pull is None, "still sending"

    def value(self):
        return 1 if self.n in high else 0

    def irq(self, handler, trigger=None):
        irqs[self.n] = handler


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
clock.sleep_ms = lambda ms: None
clock.ticks_diff = lambda a, b: a - b
clock.ticks_add = lambda a, b: a + b
module("machine", Pin=Pin, UART=UART, I2C=I2C, mem32=mem)
module("settings", get=store.get, set=store.__setitem__, save=lambda: None)
module("app", App=App)
module("events")
module("events.input", BUTTON_TYPES=TYPES, ButtonDownEvent=Event, ButtonUpEvent=3)
module("system")
module("system.hexpansion")
module("system.hexpansion.events", HexpansionInsertionEvent=1, HexpansionRemovalEvent=2)
module("system.backleds")
module("system.backleds.app", active_back_leds=[False] * 6)


class Leds:
    def __init__(self):
        self.set, self.written = {}, {}

    def __setitem__(self, n, colour):
        self.set[n] = colour

    def write(self):
        self.written = self.set.copy()


COLOURS = [(255, 0, 0), (255, 255, 0), (0, 255, 0), (0, 255, 255), (0, 0, 255), (255, 0, 255)]
leds = Leds()
module("tildagonos", tildagonos=module("t", leds=leds), led_colours=COLOURS[:])
module("system.eventbus", eventbus=module("bus", on=lambda *a: None))
# The app as a package, whatever this folder is called
package = module("serial_link", __name__="serial_link", __spec__=None)
package.__path__ = HERE + "/.." if sys.implementation.name == "micropython" else [HERE + "/.."]
from serial_link import app as A, link, portled, talk  # noqa: E402

A.time = talk.time = link.time = clock
wire = [b"", False]  # what is waiting to be read; whether what is printed comes back


def read(most=256):
    got, wire[0] = wire[0][:most], wire[0][most:]
    return got


def said(*words):
    lines.append(" ".join(words))
    if wire[1]:
        wire[0] += (lines[-1] + "\r\n").encode()


lines = []
real_read, talk.read, talk.print = talk.read, read, said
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
        a._up(Event(TYPES[name]))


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


def on_a_row(row):
    restart()
    lines.clear()
    wire[:] = [b"", False]
    link.start(1)
    a = fresh()
    a.menu = True
    a.picked = A.ROWS.index(row)
    now[0] += 1000
    a.update(0)
    now[0] += 500
    a.update(0)
    press(a, "CONFIRM")
    return a


def types(a, data):
    wire[0] += data
    now[0] += 50
    a.update(0)


def test_two_way():
    a = on_a_row("Two-way test")
    number = a.page.number
    assert len(number) == 4 and number in lines[0]
    c = Ctx()
    a.draw(c)
    assert not any(number in w for w in c.words)  # only the Pi has it
    types(a, b"12\r")
    assert a.page.done is None and a.page.said == "Got 12"
    types(a, number[:2].encode())
    types(a, b"x\x7f" + number[2:].encode())
    assert a.page.done is None
    types(a, b"\r")
    assert a.page.done is True and lines[-1] == "Serial link: both ways work"
    press(a, "CONFIRM")  # again
    assert a.page.done is None
    press(a, "CANCEL")
    assert a.page is None and a.gone == 0


def test_two_way_fails():
    for data, said_ in ((b"", "Nothing came back"), (b"\x00", "Not the number"), (b"99\r", "Not the number")):
        a = on_a_row("Two-way test")
        types(a, data)
        for _ in range(41):
            now[0] += 500
            a.update(0)
        assert (a.page.done, a.page.said) == (False, said_), a.page.said
    a = on_a_row("Loopback test")
    wire[1] = True  # joined by mistake: its own number mustn't pass
    a.page = talk.TwoWay()
    types(a, b"")
    assert (a.page.done, a.page.said) == (False, "It hears itself")


def test_loopback():
    for back, done, said_ in ((True, True, "Loopback works"), (False, False, "Nothing came back")):
        a = on_a_row("Loopback test")
        wire[1] = back
        a.held = True
        now[0] += 200
        a.update(0)
        a._down(Event(TYPES["CONFIRM"]))  # the badge repeating the C that opened it
        assert a.page == "loopback"
        a._up(Event(TYPES["CONFIRM"]))
        press(a, "CONFIRM")
        if back:
            wire[0] = b"[Screen reader] Loopback\r\n" + wire[0]
        for _ in range(5):
            types(a, b"")
            now[0] += 450
        assert (a.page.done, a.page.said) == (done, said_), a.page.said


def test_the_tests_need_the_link():
    a = on_a_row("Monitor")
    link.stop()
    press(a, "CANCEL")
    press(a, "UP", "CONFIRM")
    assert a.page is None and a.error == "Switch the link on first"


def test_monitor():
    a = on_a_row("Monitor")
    c = Ctx()
    types(a, b"a b\t\r")
    a.draw(c)
    types(a, b"\nc\rd\n\n\x1b\xe9")
    a.draw(c)
    assert a.page.count == 13
    M = True
    assert a.page.rows == [[("a", False), ("\xb7", M), ("b", False), ("\\t\\r\\n", M)],
                           [("c", False), ("\\r", M)], [("d", False), ("\\n", M)], [("\\n", M)],
                           [("\\x1b\\xe9", M)]], a.page.rows
    press(a, "RIGHT")
    a.draw(c)
    assert a.page.rows == [[("a b    ", False)], [("c", False)], [("d", False)], [], [("\\x1b\\xe9", M)]]
    press(a, "CONFIRM")
    a.draw(c)
    assert a.page.rows == [[]] and a.page.count == 0
    types(a, b"x" * 2000)
    for _ in range(9):
        types(a, b"")
        a.draw(c)
    assert a.page.count == 2000 and len(a.page.rows) == 8 and len(a.page.rows[0][0][0]) == 26
    now[0] += 5000  # left and came back
    a.update(0)
    assert a.page is None


def test_the_real_read_does_not_wait():
    assert isinstance(real_read(4), bytes)


def test_swapped_wires():
    restart()
    boot("")
    high.clear()
    high.add(39)
    a = fresh()
    press(a, "CONFIRM")
    assert (a.said, a.swapped, link.where()) == ("On, pins swapped", True, (1, True))
    c = Ctx()
    a.draw(c)
    assert "HS_F: probe TX   HS_G: probe RX" in c.words
    press(a, "RIGHT", "DOWN", "CONFIRM")
    assert "tx=40, rx=39" in boot() and link.boot_port() == 1
    b = fresh()  # an app opened later sees it too
    assert (b.on, b.swapped, b.boot) == (1, True, 1)
    a.updated = now[0]
    high.clear()
    high.add(40)  # put right: the two-way test sees it, and boot.py follows
    a.update(0)
    press(a, "DOWN", "CONFIRM")
    assert link.where() == (1, False) and "tx=39, rx=40" in boot() and a.page.done is None
    high.clear()  # can't tell: as it was
    press(a, "CANCEL")
    press(a, "CONFIRM")
    assert link.where() == (1, False)


def test_no_probe():
    restart()
    high.clear()
    a = fresh()
    press(a, "CONFIRM")
    assert a.said == "On, but no probe found" and link.where() == (1, False) and not a.probe
    high.add(40)
    press(a, "RIGHT", "UP", "UP", "UP")
    press(a, "CONFIRM")
    assert a.probe and a.page.done is None


def test_both_high():
    for pin, other, swapped in ((39, 40, True), (40, 39, False)):
        restart()
        high.update((39, 40))
        a = fresh()
        press(a, "CONFIRM")
        assert a.page.said == "Type on the Pi" and link.where() is None
        for _ in range(2):
            irqs[pin](None)
            irqs[other](None)
        types(a, b"")
        assert a.page.done is None
        for _ in range(9):
            irqs[pin](None)
        types(a, b"")
        assert a.page.done is True and link.where() == (1, swapped) and irqs[pin] is None
        press(a, "CANCEL")
        assert a.on == 1 and a.page is None
    restart()
    high.update((39, 40))
    a = fresh()
    press(a, "CONFIRM")
    for _ in range(41):
        now[0] += 500
        a.update(0)
    assert a.page.said == "Can't tell" and link.where() is None
    press(a, "CONFIRM")
    assert a.page.done is None and irqs[39]
    press(a, "CANCEL")
    assert a.page is None and irqs[39] is None and not a.on


def test_the_port_led():
    restart()
    a = fresh()
    active, colours = portled.active, portled.led_colours
    active[2] = True  # another port, left alone
    a.port = 1
    leds.written = {}

    def ticks(n, sent=0, received=0):
        got = []
        for _ in range(n):
            mem[portled.SENT] = (mem[portled.SENT] + sent) & 0x3FF
            mem[portled.RECEIVED] = ((mem[portled.RECEIVED] >> 11) + received & 0x3FF) << 11
            a.background_update(50)
            got.append(leds.written.get(13))
        return got

    off, green, blue, both = (0, 0, 0), (0, 255, 0), (0, 0, 255), (0, 255, 255)
    assert ticks(3, 5, 5) == [None] * 3  # the link is off
    press(a, "CONFIRM")
    assert ticks(3) == [off] * 3 and active[0] and colours[0] == off
    assert ticks(1, 1) + ticks(4) == [green, green, off, off, off]
    assert ticks(1, 0, 1) + ticks(4) == [blue, blue, off, off, off]
    assert ticks(8, 3, 3) == [both, both, off, off] * 2  # it flashes
    ticks(9)
    ticks(1, 1)
    assert ticks(1, 0, 1) + ticks(5) == [green, off, off, blue, blue, off]  # one while lit isn't lost
    assert colours[0] == off and colours[1:] == COLOURS[1:]
    e = Module()
    e.port = 1
    a.led.inserted(e)
    press(a, "CONFIRM")  # off: as the firmware had it, with what was plugged in since
    assert ticks(1) == [COLOURS[0]] and colours == COLOURS and active == [True, False, True] + [False] * 3
    press(a, "CONFIRM")
    ticks(1)
    a.led.removed(e)
    press(a, "RIGHT", "UP", "UP", "UP", "UP", "UP", "RIGHT")  # another port: the link goes off
    assert a.port == 2 and ticks(1) == [off] and colours == COLOURS and not active[0]
    active[2] = False


def test_the_wires_flash():
    white = (1, 1, 1)
    for swapped in (False, True):
        restart()
        if swapped:
            high.clear()
            high.add(39)
        a = fresh()
        press(a, "CONFIRM")
        a.background_update(50)
        got = []
        for sent, received in ((0, 0), (1, 0), (0, 0), (0, 0), (0, 1 << 11), (0, 0), (0, 0), (1, 1 << 11)):
            mem[portled.SENT] += sent
            mem[portled.RECEIVED] += received
            a.background_update(50)
            c = Ctx()
            a.draw(c)
            got.append(tuple(x == white for x in c.colours[2:4]))  # after the black and the picture
        assert got[:3] == [(False, False), (True, False), (True, False)], got
        assert (False, True) in got and got[3] == (False, False), got
        a.led.paint((0, 255, 0))
        press(a, "CONFIRM")
        a.background_update(50)
        c = Ctx()
        a.draw(c)
        assert white not in c.colours  # off: nothing stays lit


def test_a_boot_file_it_cannot_read_is_left_alone():
    restart()
    boot("precious = 1\n")
    a = fresh()
    press(a, "CONFIRM", "RIGHT", "DOWN")

    def broken(name, mode="r"):
        assert mode == "r", "written over"
        raise OSError(5, "EIO")

    link.open = broken
    try:
        press(a, "CONFIRM")
        assert a.error
    finally:
        del link.open
    assert boot() == "precious = 1\n"
    text = "a = 1\n"
    for after in ("", "\n\nb = 2\n"):  # blank lines after ours are theirs
        boot(text)
        link.set_boot(1)
        boot(boot() + after)
        link.set_boot(None)
        assert boot() == text + after


def test_a_failure_while_typing():
    restart()
    high.update((39, 40))
    a = fresh()
    press(a, "CONFIRM")

    def full(n, swapped):
        raise OSError(28, "ENOSPC")

    a.boot, was, link.set_boot = 1, link.set_boot, full
    try:
        for _ in range(9):
            irqs[40](None)
        types(a, b"")  # an error here would stop the app
    finally:
        link.set_boot = was
    assert a.page.done is False and a.page.said == "That failed" and a.on == 1


def test_c_after_finding_the_pin_goes_back():
    restart()
    high.update((39, 40))
    a = fresh()
    press(a, "CONFIRM")
    for _ in range(9):
        irqs[40](None)
    types(a, b"")
    press(a, "CONFIRM")
    assert a.page is None and link.where() == (1, False)


def test_the_hexpansion_comes_out():
    restart()
    a = fresh()
    press(a, "CONFIRM")
    e = Module()
    e.port = 2
    a._removed(e)
    assert link.where() == (1, False)
    a.background_update(50)
    mem[OUT + 4 * 39] = 0x100  # the firmware lets go of the pins, but the REPL still listens
    a.update(0)
    assert not a.on and mem[IN] & 0x3F == 40
    e.port = 1
    a._removed(e)
    assert mem[IN] == 0x38 and a.error == "Hexpansion out: link off"


def test_the_led_after_a_crash():
    restart()
    a = fresh()
    press(a, "CONFIRM")
    a.background_update(50)  # and the app stops here, with the LED dark
    b = fresh()
    b.background_update(50)
    press(b, "CONFIRM")
    b.background_update(50)
    assert portled.led_colours == COLOURS and not portled.active[0] and not portled.taken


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
    press(a, "RIGHT", "DOWN", "CONFIRM")
    assert a.error == "Switch the link on first" and boot() == "# mine\nx = 1"
    press(a, "CANCEL", "CONFIRM")
    assert (a.on, a.said) == (1, "On")
    press(a, "RIGHT", "CONFIRM")
    assert a.boot == 1 and boot().startswith("# mine\nx = 1\n# serial link: start\n")
    restart()  # and what boot.py does then
    exec(boot(), {})
    assert link.port() == 1 and pins[40] == Pin.PULL_UP
    a = fresh()
    assert a.on == a.boot == 1
    press(a, "RIGHT", "DOWN", "CONFIRM")
    assert boot() == "# mine\nx = 1\n" and a.boot is None
    press(a, "CONFIRM", "UP", "RIGHT")  # another port: all off
    assert (a.port, a.on, a.boot, link.port()) == (2, None, None, None) and boot() == "# mine\nx = 1\n"
    assert store["serial_link_port"] == 2 and fresh().port == 2
    press(a, "LEFT", "LEFT")
    assert a.port == 6
    press(a, "CANCEL", "CANCEL")
    assert a.gone == 1


def test_a_port_in_use():
    restart()
    boot("")
    store.clear()
    seen[1] = [0x50, 0x6A]
    a = fresh()
    press(a, "CONFIRM")
    assert a.error == "Port 1 is in use. C: use it" and not a.on
    press(a, "RIGHT", "CANCEL", "CONFIRM")  # not straight away: it asks again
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


def test_a_held_c_switches_once():
    restart()
    a = fresh()
    now[0] += 100
    a.update(0)
    a._down(Event(TYPES["CONFIRM"]))
    for _ in range(7):
        now[0] += 450  # about 300 ms, or more when the badge is busy
        a.update(0)
        a._down(Event(TYPES["CONFIRM"]))
        assert a.on == 1
    a._up(Event(TYPES["CONFIRM"]))
    press(a, "CONFIRM")
    assert not a.on


def test_odd_lines_in_boot_are_left_alone():
    restart()
    text = "a = 1\n# serial link: start\nsomeone cut the rest"
    boot(text)
    a = fresh()
    assert a.error == "odd lines in boot.py"
    press(a, "CONFIRM", "RIGHT", "DOWN", "CONFIRM")
    assert boot() == text and a.error == "odd lines in boot.py"


class Ctx:
    CENTER = LEFT = RIGHT = MIDDLE = 0

    def __init__(self):
        self.words = []
        self.colours = []

    def __getattr__(self, name):
        if name == "a11y":
            return None

        def call(*args):
            if name == "rgb":
                self.colours.append(args)
            if name == "text_width":
                return 7 * len(args[0])
            if name == "text":
                self.words.append(args[0])
            return self
        return call


def test_drawing():
    restart()
    a = fresh()
    for error in ("", "x" * 90):
        a.error = error
        a.menu = not error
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

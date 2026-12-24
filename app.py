"""Serial link: the badge's REPL on a hexpansion port, for testing with USB host on."""

import time

import settings
from app import App
from events.input import BUTTON_TYPES, ButtonDownEvent
from machine import I2C
from system.eventbus import eventbus

from . import link

SETTING = "serial_link_port"
ROWS = ("Link", "Port", "At start-up", "Test")
PAUSE, GAP = 500, 600  # ms: as the app opens, C is ignored until it has been up for PAUSE


def something_in(port):
    """Whether a hexpansion with an EEPROM is in a port: its pins are for its own use."""
    try:
        return any(0x50 <= a <= 0x57 for a in I2C(port).scan())
    except OSError:
        return False


class SerialLinkApp(App):
    def __init__(self):
        super().__init__()
        self.error = ""
        self.said = ""
        self.sure = None  # the port that C, pressed again, uses though something is in it
        self.sent = 0
        self.picked = 0
        self.boot = None
        self.updated = self.paused = time.ticks_add(time.ticks_ms(), -2 * GAP)
        self.on = link.port()
        try:
            self.boot = link.boot_port()
        except ValueError as e:
            self.error = str(e)
        saved = settings.get(SETTING)
        self.port = self.on or self.boot or (saved if saved in link.PINS else 1)
        eventbus.on(ButtonDownEvent, self._down, self)

    def update(self, delta):
        now = time.ticks_ms()
        if time.ticks_diff(now, self.updated) > GAP:
            self.paused = now  # just come to the front
        self.updated = now
        self.on = link.port()  # another app may have taken the pins
        return True

    def _down(self, event):
        for name in ("CANCEL", "CONFIRM", "LEFT", "RIGHT", "UP", "DOWN"):
            if BUTTON_TYPES[name] in event.button:
                break
        else:
            return
        now = time.ticks_ms()
        if name == "CONFIRM":  # the badge repeats a held C: it mustn't switch anything on
            if time.ticks_diff(now, self.updated) > GAP or time.ticks_diff(now, self.paused) < PAUSE:
                self.paused = now
                return
        sure, self.sure = self.sure, None
        self.error = self.said = ""
        try:
            if name == "CANCEL":
                self.minimise()
            elif name in ("UP", "DOWN"):
                self.picked = (self.picked + (1 if name == "DOWN" else -1)) % len(ROWS)
            elif ROWS[self.picked] == "Port":
                self.change_port(-1 if name == "LEFT" else 1)
            elif ROWS[self.picked] == "Link":
                self.switch(sure)
            elif ROWS[self.picked] == "At start-up":
                self.start_up()
            elif name == "CONFIRM":
                self.send()
        except (OSError, ValueError) as e:
            self.error = str(e)

    def change_port(self, step):
        """The link goes off: the new port may have something in it."""
        if self.on:
            link.stop()
            self.on = None
        if self.boot:
            link.set_boot(None)
            self.boot = None
        self.port = (self.port - 1 + step) % len(link.PINS) + 1
        settings.set(SETTING, self.port)
        settings.save()

    def switch(self, sure=None):
        if self.on:
            link.stop()
            self.said = "Off"
        elif sure != self.port and something_in(self.port):
            self.sure = self.port
            self.error = "Port %d is in use. C: use it" % self.port
        else:
            link.start(self.port)
            print("Serial link: port %d" % self.port)
            self.said = "On"
        self.on = link.port()

    def start_up(self):
        if self.boot:
            link.set_boot(None)
        elif self.on:
            link.set_boot(self.port)
        else:
            self.error = "Switch the link on first"
        self.boot = link.boot_port()

    def send(self):
        self.sent += 1
        print("Serial link: test %d, %d s after the start" % (self.sent, time.ticks_ms() // 1000))
        self.said = "Test %d sent" % self.sent if self.on else "Link is off: sent to USB only"

    def value(self, row):
        return {"Link": "on" if self.on else "off", "Port": str(self.port),
                "At start-up": "on" if self.boot else "off", "Test": ""}[row]

    def draw(self, ctx):
        ctx.save()
        ctx.rgb(0, 0, 0).rectangle(-120, -120, 240, 240).fill()
        ctx.text_baseline = ctx.MIDDLE
        self._centred(ctx, "Serial link", -92, 20, (0.8, 0.85, 1.0))
        for i, row in enumerate(ROWS):
            y = -58 + i * 24
            if i == self.picked:
                ctx.rgb(0.16, 0.26, 0.42).rectangle(-94, y - 11, 188, 22).fill()
            ctx.font_size = 16
            ctx.text_align = ctx.LEFT
            ctx.rgb(0.92, 0.92, 0.92).move_to(-86, y).text(row)
            ctx.text_align = ctx.RIGHT
            on = self.value(row) == "on"
            ctx.rgb(*((0.3, 1, 0.4) if on else (0.92, 0.92, 0.92))).move_to(86, y).text(self.value(row))
        grey = (0.6, 0.6, 0.6)
        self._centred(ctx, "HS_F: probe RX   HS_G: probe TX", 37, 13, (0.65, 0.8, 1.0))
        self._centred(ctx, "115200 baud, 3.3 V only", 53, 13, (0.65, 0.8, 1.0))
        if self.error:
            self._centred(ctx, self.error[:30], 73, 13, (1, 0.4, 0.3))
        else:
            self._centred(ctx, self.said, 73, 14, (0.3, 1, 0.4))
        self._centred(ctx, "C: change   F: leave", 93, 13, grey)
        ctx.restore()

    def _centred(self, ctx, text, y, size, colour):
        ctx.text_align = ctx.CENTER
        ctx.font_size = size
        ctx.rgb(*colour).move_to(0, y).text(text)


__app_export__ = SerialLinkApp

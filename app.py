"""Serial link: the badge's REPL on a hexpansion port, for testing with USB host on."""

import time

import settings
from app import App
from events.input import BUTTON_TYPES, ButtonDownEvent, ButtonUpEvent
from machine import I2C
from system.eventbus import eventbus
from system.hexpansion.events import HexpansionInsertionEvent, HexpansionRemovalEvent

from . import link, logo, portled, talk

SETTING = "serial_link_port"
ROWS = ("Port", "At start-up", "Two-way test", "Loopback test", "Monitor")
HELD = 1000  # ms: with no C for this long, its release was missed
PAUSE, GAP = 500, 600  # ms: as the app opens, C is ignored until it has been up for PAUSE

GREY = (0.6, 0.6, 0.6)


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
        self.page = None  # or a talk.Test, a talk.Monitor, or "loopback" before that test starts
        self.last_c = 0
        self.held = False  # C is still down: the badge sends it again about every 300 ms
        self.menu = False  # the main page, or the menu beside it
        self.probe = True  # False: on, but no probe was found
        self.picked = 0
        self.boot = None
        self.updated = self.paused = time.ticks_add(time.ticks_ms(), -2 * GAP)
        self.on, self.swapped = link.where() or (None, False)
        try:
            self.boot = link.boot_port()
        except ValueError as e:
            self.error = str(e)
        saved = settings.get(SETTING)
        self.port = self.on or self.boot or (saved if saved in link.PINS else 1)
        self.linked = self.on  # the port it was last on, after another app or the firmware takes it
        self.led = portled.PortLed()
        eventbus.on(HexpansionInsertionEvent, self.led.inserted, self)
        eventbus.on(HexpansionRemovalEvent, self.led.removed, self)
        eventbus.on(HexpansionRemovalEvent, self._removed, self)
        eventbus.on(ButtonDownEvent, self._down, self)
        eventbus.on(ButtonUpEvent, self._up, self)

    def background_update(self, delta):
        """Every 50 ms, whatever app is in front."""
        port = link.port()
        self.linked = port or self.linked
        self.led.tick(port)

    def update(self, delta):
        now = time.ticks_ms()
        if time.ticks_diff(now, self.updated) > GAP:
            self.paused = now  # just come to the front
            self.held = False
            self.close()
        self.updated = now
        self.on, self.swapped = link.where() or (None, self.swapped)  # another app may have taken the pins
        if isinstance(self.page, talk.Monitor):
            self.page.add(talk.read())
        elif isinstance(self.page, talk.Test) and self.page.done is None:
            self.page.step()
        return True

    def close(self):
        if isinstance(self.page, (talk.Test, talk.Monitor)):
            self.page.close()
        self.page = None

    def _page_down(self, name, again):
        page = self.page
        if name == "CANCEL":
            self.close()
        elif isinstance(page, talk.Monitor):
            if name == "CONFIRM":
                page.clear()
            elif name in ("LEFT", "RIGHT"):
                page.white = not page.white
                page.again()
        elif name == "CONFIRM" and not again:
            if page == "loopback":
                self.page = talk.Loopback()
            elif isinstance(page, talk.WhichPin) and page.done:
                self.close()
            elif page.done is not None:
                self.page = page.again()

    def _removed(self, event):
        """The firmware lets go of a port's pins when its hexpansion comes out, but the REPL would
        still be listening there, to whatever goes in next."""
        if event.port == self.linked:
            self.close()
            link.stop()
            self.on = self.linked = None
            self.said = ""
            self.error = "Hexpansion out: link off"

    def _up(self, event):
        if BUTTON_TYPES["CONFIRM"] in event.button:
            self.held = False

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
        again = name == "CONFIRM" and self.held and time.ticks_diff(now, self.last_c) < HELD
        if name == "CONFIRM":
            self.last_c, self.held = now, True
        if self.page:
            return self._page_down(name, again)
        if again:
            return
        sure, self.sure = self.sure, None
        self.error = self.said = ""
        try:
            if not self.menu:
                if name == "CANCEL":
                    self.minimise()
                elif name == "CONFIRM":
                    self.switch(sure)
                elif name in ("LEFT", "RIGHT"):
                    self.menu = True
            elif name == "CANCEL":
                self.menu = False
            elif name in ("UP", "DOWN"):
                self.picked = (self.picked + (1 if name == "DOWN" else -1)) % len(ROWS)
            elif ROWS[self.picked] == "Port":
                self.change_port(-1 if name == "LEFT" else 1)
            elif name != "CONFIRM":
                self.menu = False
            elif ROWS[self.picked] == "At start-up":
                self.start_up()
            else:
                self.open(ROWS[self.picked])
        except (OSError, ValueError) as e:
            self.error = str(e)

    def change_port(self, step):
        """The link goes off: the new port may have something in it."""
        if self.on:
            link.stop()
            self.on = self.linked = None
        if self.boot:
            link.set_boot(None)
            self.boot = None
        self.port = (self.port - 1 + step) % len(link.PINS) + 1
        settings.set(SETTING, self.port)
        settings.save()

    def switch(self, sure=None):
        if self.on:
            link.stop()
            self.linked = None
            self.said = "Off"
        elif sure != self.port and something_in(self.port):
            self.sure = self.port
            self.error = "Port %d is in use. C: use it" % self.port
        else:
            f, g = link.look(self.port)
            if f and g:
                self.page = talk.WhichPin(self.port, self.connect)
            elif f or g:
                self.said = self.connect(f)
            else:
                self.connect(False)
                self.probe = False
                self.said = "On, but no probe found"
        self.on = link.port()

    def connect(self, swapped):
        """Switch on, sending on HS_F, or on HS_G if swapped. Returns what to say."""
        link.start(self.port, swapped)
        self.on, self.swapped, self.probe = self.port, swapped, True
        self.linked = self.port
        if self.boot:
            link.set_boot(self.port, swapped)
        print("Serial link: port %d%s" % (self.port, ", pins swapped" if swapped else ""))
        return "On, pins swapped" if swapped else "On"

    def start_up(self):
        if self.boot:
            link.set_boot(None)
        elif self.on:
            link.set_boot(self.port, self.swapped)
        else:
            self.error = "Switch the link on first"
        self.boot = link.boot_port()

    def open(self, row):
        if row == "Monitor":
            talk.drain()
            self.page = talk.Monitor(188, 8)
        elif not self.on:
            self.error = "Switch the link on first"
        elif row == "Loopback test":
            self.page = "loopback"
        else:
            f, g = link.look(self.port)  # the wires may have changed since it went on
            self.connect(f if f != g else self.swapped)
            self.probe = f or g
            self.page = talk.TwoWay()

    def value(self, row):
        return {"Port": str(self.port),
                "At start-up": "on" if self.boot else "off"}.get(row, ">")

    def draw(self, ctx):
        ctx.save()
        ctx.rgb(0, 0, 0).rectangle(-120, -120, 240, 240).fill()
        ctx.text_baseline = ctx.MIDDLE
        if isinstance(self.page, talk.Monitor):
            self.draw_monitor(ctx, self.page)
        elif self.page:
            self.draw_test(ctx, self.page)
        elif self.menu:
            self.draw_menu(ctx)
        else:
            self.draw_main(ctx)
        ctx.restore()

    def quiet(self, ctx, text):
        """The firmware prints words that change on the screen. On these pages that would go down
        the link in the middle of a test, or round and round in the monitor: give it these."""
        reader = getattr(ctx, "a11y", None)
        if reader:
            reader.add_alt(self, text)

    def draw_test(self, ctx, page):
        ready = page == "loopback"
        self._centred(ctx, "Loopback test" if ready else page.TITLE, -80, 20, (0.8, 0.85, 1.0))
        if ready:
            self.quiet(ctx, "Loopback test")
            for i, text in enumerate(("Take the probe's wires off", "HS_F and HS_G, then join",
                                      "HS_F to HS_G")):
                self._centred(ctx, text, -28 + i * 20, 15, (0.92, 0.92, 0.92))
            self._centred(ctx, "C: start   F: back", 80, 13, GREY)
            return
        self.quiet(ctx, page.TITLE if page.done is None else page.said)
        colour = {None: (0.92, 0.92, 0.92), True: (0.3, 1, 0.4), False: (1, 0.4, 0.3)}[page.done]
        self._centred(ctx, page.said, -20, 20, colour)
        self._centred(ctx, page.hint, 10, 14, (0.65, 0.8, 1.0))
        if page.done is None:
            self._centred(ctx, "%d s" % ((page.left() + 999) // 1000), 40, 16, GREY)
        again = page.done is not None and not (page.done and isinstance(page, talk.WhichPin))
        self._centred(ctx, "C: again   F: back" if again else "F: back", 80, 13, GREY)

    def draw_monitor(self, ctx, page):
        self.quiet(ctx, "Monitor")
        self._centred(ctx, "Monitor", -98, 16, (0.8, 0.85, 1.0))
        self._centred(ctx, "%d bytes in" % page.count + ("" if self.on else ", USB only"), -80, 12, GREY)
        ctx.font_size = 14
        ctx.text_align = ctx.LEFT
        page.lay_out(ctx.text_width)
        for i, row in enumerate(page.rows):
            x = -94
            for text, mark in row:
                ctx.rgb(*((1, 0.7, 0.2) if mark else (0.92, 0.92, 0.92))).move_to(x, -58 + i * 16).text(text)
                x += ctx.text_width(text)
        self._centred(ctx, "< >: white space " + ("on" if page.white else "off"), 78, 12, GREY)
        self._centred(ctx, "C: clear   F: back", 95, 12, GREY)

    def draw_main(self, ctx):
        """Green: on. Amber: on, but no probe found. Grey: off."""
        colour = GREY if not self.on else (0.3, 1, 0.4) if self.probe else (1, 0.75, 0)
        swapped = self.on and self.swapped
        _, sending, receiving = self.led.colour  # in time with the port's LED
        logo.draw(ctx, colour, swapped, sending, receiving)
        self._centred(ctx, "Serial link", -80, 20, (0.8, 0.85, 1.0))
        self._centred(ctx, "Port %d: %s" % (self.port, "on" if self.on else "off"), -54, 18, colour)
        self._centred(ctx, "HS_F: probe %s   HS_G: probe %s" % (("TX", "RX") if swapped else ("RX", "TX")),
                      45, 13, (0.65, 0.8, 1.0))
        self._centred(ctx, "115200 baud, 3.3 V only", 60, 13, (0.65, 0.8, 1.0))
        self.message(ctx, 76)
        self._centred(ctx, "C: on or off   < >: menu", 91, 13, GREY)
        self._centred(ctx, "F: leave", 105, 12, GREY)

    def message(self, ctx, y):
        if self.error:
            self._centred(ctx, self.error[:30], y, 13, (1, 0.4, 0.3))
        elif self.said not in ("On", "Off"):  # the main page says that already
            self._centred(ctx, self.said, y, 14, (0.3, 1, 0.4) if self.probe else (1, 0.75, 0))

    def draw_menu(self, ctx):
        self._centred(ctx, "Serial link", -92, 20, (0.8, 0.85, 1.0))
        for i, row in enumerate(ROWS):
            y = -56 + i * 24
            if i == self.picked:
                ctx.rgb(0.16, 0.26, 0.42).rectangle(-94, y - 11, 188, 22).fill()
            ctx.font_size = 16
            ctx.text_align = ctx.LEFT
            ctx.rgb(0.92, 0.92, 0.92).move_to(-86, y).text(row)
            ctx.text_align = ctx.RIGHT
            on = self.value(row) == "on"
            ctx.rgb(*((0.3, 1, 0.4) if on else (0.92, 0.92, 0.92))).move_to(86, y).text(self.value(row))
        self.message(ctx, 68)
        self._centred(ctx, "C: choose   F: back", 92, 13, GREY)

    def _centred(self, ctx, text, y, size, colour):
        ctx.text_align = ctx.CENTER
        ctx.font_size = size
        ctx.rgb(*colour).move_to(0, y).text(text)


__app_export__ = SerialLinkApp

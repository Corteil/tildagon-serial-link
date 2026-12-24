"""The LED beside the link's port: green as the badge sends, blue as it receives, both at once
light blue. Off when there is nothing."""

import machine
from tildagonos import led_colours, tildagonos

try:
    from system.backleds.app import active_back_leds as active
except ImportError:
    active = [False] * 6

# Where serial port 0 has got to in its store of bytes sent, and received. They move on with each
# byte, so looking at them disturbs nothing.
SENT, RECEIVED = 0x60000064, 0x60000068
ON = 2  # ticks of 50 ms that it is lit, and then dark, so that it flashes in steady traffic
OFF = (0, 0, 0)
THEIRS = tuple(led_colours)  # from here, in case the app is stopped part way and opened again
taken = {}  # port: whether a hexpansion was in it, for the same reason


class PortLed:
    """The firmware paints the port LEDs again every 50 ms, from led_colours and for the ports in
    active, so those are changed for our port, and put back as the link goes off."""

    def __init__(self):
        self.port = None
        self.colour = OFF

    def inserted(self, event):
        if event.port in taken:
            taken[event.port] = True

    def removed(self, event):
        if event.port in taken:
            taken[event.port] = False

    def tick(self, port):
        """port: the one the link is on, or None."""
        if port != self.port:
            if self.port:
                led_colours[self.port - 1] = THEIRS[self.port - 1]
                there = active[self.port - 1] = taken.pop(self.port)
                self.show(self.port, THEIRS[self.port - 1] if there else OFF)
            self.port = port
            if port:
                taken.setdefault(port, active[port - 1])
                self.at = self.where()
                self.sent = self.received = False
                self.count = 0
                self.paint(OFF)
        if not port:
            self.colour = OFF
            return
        at = self.where()
        self.sent = self.sent or at[0] != self.at[0]
        self.received = self.received or at[1] != self.at[1]
        self.at = at
        active[port - 1] = True
        if self.count:
            self.count -= 1
        if not self.count:
            if self.colour != OFF:
                self.paint(OFF)
                self.count = ON
            elif self.sent or self.received:
                self.paint((0, 255 if self.sent else 0, 255 if self.received else 0))
                self.sent = self.received = False
                self.count = ON

    def where(self):
        return machine.mem32[SENT] & 0x3FF, machine.mem32[RECEIVED] >> 11 & 0x3FF

    def paint(self, colour):
        self.colour = colour
        led_colours[self.port - 1] = colour
        self.show(self.port, colour)

    def show(self, port, colour):
        """Now, and also when an app has told the firmware to leave the LEDs alone."""
        tildagonos.leds[12 + port] = colour
        tildagonos.leds.write()

"""What comes in on the REPL's input: from the serial link, or from USB. The two tests, and
the monitor's lines."""

import random
import select
import sys
import time

from . import link

OURS = "Serial link:"
READER = "[Screen reader]"  # the firmware prints the screen's words after this
ANSWER_MS, LOOP_MS = 20000, 2000

_poll = select.poll()
_poll.register(sys.stdin, select.POLLIN)


def read(most=256):
    """The bytes waiting, without waiting for more."""
    got = bytearray()
    source = getattr(sys.stdin, "buffer", sys.stdin)
    while len(got) < most and any(e[1] & select.POLLIN for e in _poll.poll(0)):
        b = source.read(1)
        if not b:
            break
        got.extend(b)
    return bytes(got)


def drain():
    for _ in range(8):
        if not read():
            break


def shown(line):
    """A line that came in, safe to show."""
    return "".join(c if " " <= c <= "~" else "?" for c in line[:12])


class Test:
    """One go at a test. done: None while it runs, then True or False; said and hint say why."""

    def __init__(self):
        drain()
        self.done = None
        self.hint = ""
        self.heard = False
        self.line = ""
        self.number = str(random.randint(1000, 9999))
        self.began = time.ticks_ms()
        self.begin()

    def finish(self, well, said, hint=""):
        self.done, self.said, self.hint = well, said, hint

    def again(self):
        return type(self)()

    def close(self):
        drain()  # or it would be typed into the REPL later

    def left(self):
        return max(0, self.TIME - time.ticks_diff(time.ticks_ms(), self.began))

    def step(self):
        for b in read():
            if self.done is not None:
                return
            self.heard = True
            if b in (10, 13):
                line, self.line = self.line.strip(), ""
                if line:
                    self.got(line)
            elif b in (8, 127):
                self.line = self.line[:-1]
            else:
                self.line = (self.line + chr(b))[-80:]
        if self.done is None and not self.left():
            self.late()


class TwoWay(Test):
    """The number goes to the Pi and somebody types it back. The badge doesn't show it, so the
    right answer means that both directions work."""

    TITLE, TIME = "Two-way test", ANSWER_MS

    def begin(self):
        self.said = "Waiting for the Pi..."
        self.hint = "Type its number there"
        print(OURS, "type", self.number, "and press Enter (it won't show as you type)")

    def got(self, line):
        if line == self.number:
            self.finish(True, "Both ways work")
            print(OURS, "both ways work")
        elif OURS in line or READER in line:
            self.finish(False, "It hears itself", "HS_F and HS_G are joined")
        else:
            self.said = "Got " + shown(line)
            print(OURS, "that was", shown(line) + ", not the number. Try again")

    def late(self):
        if self.heard:
            self.finish(False, "Not the number", "Something came in: see Monitor")
        else:
            self.finish(False, "Nothing came back", "Check the probe's TX wire")
        print(OURS, "no right answer in time")


class WhichPin(Test):
    """The probe holds both wires high, so see which one moves as somebody types on the Pi."""

    TITLE, TIME = "Which pin?", ANSWER_MS

    def __init__(self, port, connect):
        self.port, self.connect = port, connect
        super().__init__()

    def again(self):
        return WhichPin(self.port, self.connect)

    def begin(self):
        self.said = "Type on the Pi"
        self.hint = "Any keys, in its terminal"
        self.listen = link.Listen(self.port)

    def step(self):
        swapped = self.listen.swapped()
        if swapped is not None:
            self.listen.close()
            try:
                self.finish(True, self.connect(swapped))
            except (OSError, ValueError) as e:  # it would stop the app from here
                self.finish(False, "That failed", str(e)[:30])
        elif not self.left():
            self.listen.close()
            self.finish(False, "Can't tell", "Is a terminal open there?")

    def close(self):
        if self.done is None:
            self.listen.close()
        drain()


class Loopback(Test):
    """HS_F joined to HS_G: what the badge sends comes straight back."""

    TITLE, TIME = "Loopback test", LOOP_MS

    def begin(self):
        self.said = "Testing..."
        self.sent = "%s loopback %s" % (OURS, self.number)
        print(self.sent)

    def got(self, line):
        if line == self.sent:
            self.finish(True, "Loopback works", "Now take the join out")

    def late(self):
        if self.heard:
            self.finish(False, "It came back wrong", "Something came in: see Monitor")
        else:
            self.finish(False, "Nothing came back", "Is HS_F joined to HS_G?")


class Monitor:
    """What comes in, in rows of (text, is a mark)."""

    def close(self):
        drain()

    KEEP = 512  # bytes, to lay out again when white space is shown or not

    def __init__(self, wide, rows):
        self.wide, self.most = wide, rows
        self.white = True
        self.clear()

    def clear(self):
        self.raw = b""
        self.count = 0
        self.again()

    def again(self):
        self.rows = [[]]
        self.x = 0
        self.after = 0  # the last byte laid out
        self.new = self.raw

    def add(self, data):
        if not data:
            return
        self.count += len(data)
        self.raw = (self.raw + data)[-self.KEEP:]
        self.new = (self.new + data)[-self.KEEP:]

    def mark(self, b):
        """What stands for a byte, and whether that is a mark for it."""
        if b in (9, 10, 13, 32):
            if self.white:
                return {9: "\\t", 10: "\\n", 13: "\\r", 32: "\xb7"}[b], True
            return {9: "    ", 32: " "}.get(b, ""), False
        if 32 < b < 127:
            return chr(b), False
        return "\\x%02x" % b, True

    def lay_out(self, width):
        """Put the new bytes in rows. width(text) is how wide it will be drawn."""
        new, self.new = self.new, b""
        for b in new:
            # A line ends after \n, or after a \r on its own, as the Enter key sends.
            if self.after == 10 or (self.after == 13 and b != 10):
                self.row()
            self.after = b
            text, mark = self.mark(b)
            if not text:
                continue
            w = width(text)
            if self.x + w > self.wide:
                self.row()
            row = self.rows[-1]
            if row and row[-1][1] == mark:
                row[-1] = (row[-1][0] + text, mark)
            else:
                row.append((text, mark))
            self.x += w

    def row(self):
        self.rows.append([])
        self.x = 0
        del self.rows[:-self.most]

# Serial link

An app for the [Tildagon badge](https://tildagon.badge.emfcamp.org/) that puts its MicroPython REPL on two pins of a
hexpansion port. A computer can then reach the badge when USB can't, for example while the badge is a USB host.

The badge's firmware already runs a REPL on the chip's serial port 0, beside the USB one, but on pins that aren't
brought out. This moves it. `print`, errors and the messages of a crash come out there, and `mpremote` should work
over it. It needs no special firmware.

**Status: new. It has only been tested on a computer, against the firmware's source (v2.2.1-rc1).**

## Wiring

A proto hexpansion and a Raspberry Pi Debug Probe (its UART socket), or another **3.3 V** serial adapter:

| Hexpansion | Pad | Adapter |
|---|---|---|
| HS_F, the badge sends | 12 | RX |
| HS_G, the badge receives | 13 | TX |
| GND | 14 | GND |

- Leave 3V3 unconnected: each side has its own power.
- A 5 V adapter can damage the badge.
- 330 Ω to 1 kΩ in each signal line protects the pins.
- HS_F and HS_G can be either way round: the app finds the adapter's TX and swaps its pins to suit.
- It needs no EEPROM. Give it a port of its own.

## Install

```sh
mpremote mkdir :apps/serial_link
mpremote cp __init__.py app.py link.py logo.py portled.py talk.py metadata.json tildagon.toml :apps/serial_link/
mpremote reset
```

## Use

On the main page C switches the link on or off, left and right open the menu, and F leaves. The wires in the picture
are green when the link is on, amber when it is on but no adapter was found, and grey when it is off. They cross when
the pins are swapped.

Each wire turns white as it carries something, in time with the LED below.

While the link is on, the LED beside its port flashes with the traffic: green as the badge sends, blue as it receives,
light blue for both. It is dark when nothing moves. This carries on after you leave the app, but after a restart it
starts once the app has been opened. With the pattern set to mirror onto the port LEDs, the flashes are fainter.

In the menu, up and down pick a line, C chooses it, and F goes back. Left and right change the port.

| Line | Does |
|---|---|
| Port | 1 to 6. Changing it switches the link and At start-up off |
| At start-up | Moves the REPL each time the badge starts. The link must be on first |
| Two-way test | Checks both directions, with the computer |
| Loopback test | Checks the badge and the hexpansion's wires, without the computer |
| Monitor | Shows what comes in |

**At start-up** adds a few lines to the badge's `boot.py`, between two marks, and takes them out again. The rest of
that file is left alone. Turn it off before you put another hexpansion in that port.

Switching the link on checks the pins, then moves the REPL to the port. If something with an EEPROM is in the port, it
asks first.

If the hexpansion is taken out while the link is on, the link goes off, so that the REPL doesn't listen to whatever is
plugged in there next. The badge only notices this if the hexpansion connects the detect pad (6) to GND.

### Which pin is which

A serial adapter holds its TX wire high when it isn't sending. Before the link goes on, and before each two-way test,
the app reads both pins without driving either, and then receives on the one that is held high.

- "On" or "On, pins swapped": it found the adapter. The bottom of the screen shows the wiring as it is.
- "On, but no probe found": neither pin is high. It uses HS_F to send. Plug the adapter in, then switch the link off
  and on, or run the two-way test, before you use it.
- "Type on the Pi": both are high, as some adapters pull RX up too. Press some keys in the terminal there, and the app
  sees which pin moves.

At start-up uses the order found last and doesn't check, so if you change the wires, run the two-way test.

### Two-way test

Open a terminal on the computer first (`mpremote connect PORT repl`). The badge sends a random 4-digit number, and you
type it back there and press Enter, within 20 seconds. The badge doesn't show the number, so a right answer means that
both directions work.

- No number on the computer: check the adapter's RX wire.
- A number, but "Nothing came back": check the adapter's TX wire.
- "Not the number": something came in. Look at it in Monitor.

### Loopback test

Take the adapter's wires off HS_F and HS_G, and join HS_F to HS_G. The badge sends a line and looks for the same line
coming back. If this passes and the two-way test doesn't, the fault is on the adapter's side. Take the join out
afterwards, or everything the badge prints is typed back into its REPL.

### Monitor

White space and other bytes that don't print are shown in orange: `·` for a space, `\t`, `\r`, `\n`, and `\x1b` and so on
for the rest. Left and right show or hide the white space, C clears. It shows what comes in, not what the badge sends.
Ctrl-C can't be shown, as it still stops the badge's apps. A large paste may lose some bytes.

What is typed over USB goes to the same place, so it counts in the tests and shows in the monitor.

With the badge and the adapter both plugged in, tell `mpremote` which to use:

```sh
ls -l /dev/serial/by-id/
mpremote connect /dev/ttyACM1 repl          # the adapter's port
mpremote connect /dev/ttyACM1 resume fs ls
```

- It runs at 115200 baud: 10 KB takes about a second.
- A line about `uart_driver_install` as the link goes on is normal. MicroPython moves the pins, then asks for a
  setting that this port doesn't have. The app reads the chip's registers to see that the pins moved.
- The first lines after a restart, from the chip itself, aren't shown.
- `mpremote` commands and Ctrl-C stop the badge's apps, as they do over USB. Restart it afterwards.

## Tests

`python3 tests/test_serial_link.py`, or with `micropython`. They use stand-ins for the badge.

MIT licence.

# Chip tools for the XGecu T48

Small programs that drive the T48's pins one by one, through [minipro](https://gitlab.com/DavidGriffith/minipro)'s library. They only work with the T48.

| Program | What it does |
|---|---|
| `eprom_bb` | Reads a 27C010 EPROM slowly, with the programming pins held at 5 V |
| `rtc_bb` | Reads, checks and sets a DS12887 / DS12C887 / M48T86 clock chip |
| `sst_id` | Reads the ID of an SST39SF010A flash chip, to check that it is seated and alive. Doesn't write or erase |
| `contact_scan` | Drives one socket pin low at a time and shows which others follow, to find solder bridges in a home-made adapter |

## Build

Linux, or WSL with the programmer attached through `usbipd`. Needs gcc, pkg-config, zlib and the libusb-1.0 development package.

```
git clone https://gitlab.com/DavidGriffith/minipro
make -C minipro
MINIPRO=$PWD/minipro sh tools/t48/build.sh       # -> tools/t48/build/
```

Tested with minipro 0.7.4. The programs use its internal functions, so other versions may need changes.

## When your programmer says an EPROM is blank

My T48's normal read of a Fairchild FM27C010Q90 returned all FF, and a chip ID of FFFF, as if the chip were empty. The same chip ran the espresso machine. Before giving up on a chip like that:

1. **Put it back in its board.** If the machine still starts, the chip is fine and the reader is the problem. Don't erase anything.
2. **Check the seating.** On the T48 the chip goes at the pin 1 end of the socket, away from the lever, with the notch away from the lever.
3. **Run the programmer's self-test** (`minipro -t`) with the socket empty, and try another USB port.
4. **Measure at the chip's legs.** Mine had 5 V on pin 32, but only about 3.3 V on VPP (pin 1).

The board holds VPP (pin 1) and PGM (pin 31) at 5 V. The programmer's routine didn't. `eprom_bb` connects both to the 5 V supply, keeps the chip enabled, and waits after each address:

```
sudo tools/t48/build/eprom_bb first.bin
sudo tools/t48/build/eprom_bb second.bin 0 0x20000 200       # again, with a longer wait
cmp first.bin second.bin && echo same
```

Read twice with different waits and compare. A full read takes about three minutes.

This only powers the chip at 5 V, so it can't program or erase it. I've used it on that one chip type.

## Clock chips

```
sudo tools/t48/build/rtc_bb probe
sudo tools/t48/build/rtc_bb read
sudo tools/t48/build/rtc_bb set 2026-01-31 14:05:00 7       # 7 = Saturday
```

`read` tells you whether the built-in battery is flat and whether the clock is running. Check new chips too: the first replacement I bought was flat. New chips usually ship with the clock stopped, and `set` starts it.

`probe` writes two test values to the last byte of the chip's memory, then puts the old value back.

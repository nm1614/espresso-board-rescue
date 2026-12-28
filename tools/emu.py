#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""
emu.py - run a program for one of the two boards in the HC08AZ emulator.

  python tools/emu.py board2 --eprom dark-roast/board/build/dark_roast.bin --seconds 10
  python tools/emu.py board2 --eprom my_dump.bin --bank 1 --seconds 30 --rtc-mode flat
  python tools/emu.py board2 --eprom my_dump.bin --key 3@1.0-1.3 --flow 0=20@2-6
  python tools/emu.py board1 --flash some_image.bin --seconds 1

Options are described by --help. No firmware comes with this repository: use
the game image, or a dump of a chip you own.
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hc08emu import Board1, Board2  # noqa: E402
from hc08emu.cpu08 import insn_length  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_EPROM = os.path.join(HERE, '..', 'dark-roast', 'board', 'build', 'dark_roast.bin')


def parse_num(s):
    return int(s, 0)


def parse_window(s):
    """'1.0-1.3' -> (1.0, 1.3); '1.0' -> (1.0, 1.0 + 0.3)"""
    if '-' in s:
        a, b = s.split('-', 1)
        return float(a), float(b)
    return float(s), float(s) + 0.3


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('board', choices=['board1', 'board2'])
    ap.add_argument('--seconds', type=float, default=5.0, help='emulated seconds to run')
    ap.add_argument('--xtal', type=float, default=4.9152,
                    help='crystal MHz (default 4.9152)')
    ap.add_argument('--eprom', default=DEFAULT_EPROM, help='board 2 EPROM image (128 KB)')
    ap.add_argument('--bank', type=int, default=0, help='EPROM bank 0-3 (DIP switch, A15/A16)')
    ap.add_argument('--flash', help='board 1 flash image (32 KB for $8000 or 64 KB)')
    ap.add_argument('--state', help='JSON file holding internal EEPROM, RTC and serial '
                    'EEPROM; loaded at power-on if it exists and saved at the end')
    ap.add_argument('--rtc-mode', choices=['ok', 'flat', 'absent'], default='ok')
    ap.add_argument('--rtc-time', help='set RTC before power-on: HH:MM[:SS][,weekday]')
    ap.add_argument('--rtc-reg', action='append', default=[], metavar='N=V',
                    help='force RTC register N to V at power-on (repeatable)')
    ap.add_argument('--input', action='append', default=[], metavar='PTxn=L[@t]',
                    help='set an input pin, e.g. PTB6=1 or PTB6=1@3.5 (at 3.5 s)')
    ap.add_argument('--key', action='append', default=[], metavar='K@t0-t1',
                    help='press key K (0-33) between t0 and t1 seconds')
    ap.add_argument('--flow', action='append', default=[], metavar='G=HZ@t0-t1',
                    help='flowmeter G (0-3) pulses at HZ between t0 and t1')
    ap.add_argument('--sci-rx', action='append', default=[], metavar='HEX@t',
                    help='feed bytes to the SCI receiver, e.g. 1C02FF@1.5; prefix '
                         'a byte with ! to set its 9th bit')
    ap.add_argument('--break', dest='breaks', action='append', default=[],
                    metavar='ADDR', help='stop at this PC (hex)')
    ap.add_argument('--trace', metavar='FILE', help='write an instruction trace')
    ap.add_argument('--trace-from', type=float, default=0.0, help='start trace at t (s)')
    ap.add_argument('--watch', action='append', default=[], metavar='LABEL=PTxn',
                    help='log level changes of an output pin')
    ap.add_argument('--quiet', action='append', default=['sci-tx'],
                    help='event kinds not to print (default: sci-tx)')
    ap.add_argument('--show', action='append', default=[], metavar='ADDR[:N]',
                    help='dump memory at the end')
    ap.add_argument('-q', action='store_true', help='print only the summary')
    a = ap.parse_args(argv)

    xtal = int(a.xtal * 1e6)
    if a.board == 'board2':
        with open(a.eprom, 'rb') as f:
            img = f.read()
        b = Board2(img, bank=a.bank, rtc_mode=a.rtc_mode, xtal_hz=xtal,
                   verbose=not a.q, quiet_kinds=a.quiet)
        if a.rtc_time:
            t, _, wd = a.rtc_time.partition(',')
            hms = [int(x) for x in t.split(':')] + [0]
            b.rtc.set_time(hms[0], hms[1], hms[2], int(wd or 1))
        if a.rtc_reg:
            b.rtc_garbage = {}
            for kv in a.rtc_reg:
                k, v = kv.split('=')
                b.rtc_garbage[parse_num(k)] = parse_num(v)
            if a.rtc_mode != 'flat':
                for k, v in b.rtc_garbage.items():
                    b.rtc.reg[k] = v
        state = a.state if a.state and os.path.exists(a.state) else None
        b.power_on(state)
    else:
        flash = None
        if a.flash:
            with open(a.flash, 'rb') as f:
                flash = f.read()
        b = Board1(flash, xtal_hz=xtal, verbose=not a.q, quiet_kinds=a.quiet)
        b.power_on()

    m = b.mcu
    for w in a.watch:
        label, pin = w.split('=')
        b.watch_pin(label, pin[2].upper(), int(pin[3]))

    # scheduled stimuli ------------------------------------------------
    for s in a.input:
        pin, _, rest = s.partition('=')
        lvl, _, at = rest.partition('@')
        p, bit, lvl = pin[2].upper(), int(pin[3]), int(lvl)
        if at:
            m.schedule_at(float(at), lambda p=p, bit=bit, lvl=lvl: b.set_input(p, bit, lvl))
        else:
            b.set_input(p, bit, lvl)
    for s in a.key:
        k, _, w = s.partition('@')
        t0, t1 = parse_window(w or '0.5')
        m.schedule_at(t0, lambda k=int(k): b.press_key(k, True))
        m.schedule_at(t1, lambda k=int(k): b.press_key(k, False))
    for s in a.flow:
        g, _, rest = s.partition('=')
        hz, _, w = rest.partition('@')
        t0, t1 = parse_window(w) if w else (0.0, a.seconds)

        def flow_on(g=int(g), hz=float(hz)):
            b.flow_hz[g] = hz
            b.log(m.time(), 'input', f'flowmeter {g} pulsing at {hz} Hz')

        def flow_off(g=int(g)):
            b.flow_hz[g] = 0.0
            b.log(m.time(), 'input', f'flowmeter {g} stopped')
        m.schedule_at(t0, flow_on)
        m.schedule_at(t1, flow_off)
    for s in a.sci_rx:
        data, _, at = s.partition('@')

        def feed(data=data):
            i = 0
            while i < len(data):
                b8 = 0
                if data[i] == '!':
                    b8 = 1
                    i += 1
                m.sci.feed(int(data[i:i + 2], 16), b8)
                i += 2
        m.schedule_at(float(at or 0), feed)
    m.breakpoints = {int(x, 16) for x in a.breaks}

    tracef = None
    if a.trace:
        tracef = open(a.trace, 'w')

        def trace(mcu):
            if mcu.time() < a.trace_from:
                return
            cpu = mcu.cpu
            pc = cpu.pc
            op = mcu.mem[pc]
            n = insn_length(op, mcu.mem[(pc + 1) & 0xFFFF]) or 1
            raw = ' '.join(f'{mcu.mem[(pc + i) & 0xFFFF]:02X}' for i in range(n))
            tracef.write(f'{mcu.cycles:12d} {raw:12s} {cpu.regs_str()}\n')
        m.trace_fn = trace

    t0 = time.perf_counter()
    reason = m.run(seconds=a.seconds)
    wall = time.perf_counter() - t0
    if tracef:
        tracef.close()

    print()
    print(f'stopped: {reason}  ({wall:.2f} s wall time, '
          f'{m.time() / wall if wall else 0:.1f}x real time)')
    print(b.summary())
    for s in a.show:
        addr, _, n = s.partition(':')
        addr, n = int(addr, 16), int(n or '16', 0)
        for i in range(0, n, 16):
            row = m.mem[addr + i:addr + min(i + 16, n)]
            print(f'  ${addr + i:04X}: ' + ' '.join(f'{x:02X}' for x in row))
    if a.board == 'board2' and a.state:
        b.save_state(a.state)
        print(f'state saved to {a.state}')
    return 0


if __name__ == '__main__':
    sys.exit(main())

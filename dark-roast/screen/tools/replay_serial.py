#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""
replay_serial.py - play a recorded board 2 stream into the real screen board
through a USB-to-TTL adapter (3.3 V!), in real time and at board 2's speeds.

    python3 replay_serial.py ../build/roast.txt [--port /dev/ttyUSB0] [--seconds N] [--dry-run]

Starts at 9600 baud and moves to 76,800 after the B7 message, as board 2 does.
Adapter TXD -> the screen's serial input (CONFIG_SB_RX_GPIO), GND -> GND, VCC unconnected.
"""
import argparse
import time

SWITCH = b'\x1b_B7\x1b\\'


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('stream')
    ap.add_argument('--port', default='/dev/ttyUSB0')
    ap.add_argument('--seconds', type=float, help='stop after this much of the recording')
    ap.add_argument('--dry-run', action='store_true', help='no port, no waiting: only check the recording')
    a = ap.parse_args()
    ev = [(int(t), int(b, 16)) for t, b in (ln.split() for ln in open(a.stream) if ln.strip())]
    if a.seconds:
        ev = [e for e in ev if e[0] <= a.seconds * 1000]
    s = None
    if not a.dry_run:
        import serial
        s = serial.Serial(a.port, 9600, rtscts=False, dsrdtr=False, xonxoff=False)
    baud, tail, i, late, t0 = 9600, b'', 0, 0.0, time.monotonic()
    sent = {9600: 0, 76800: 0}
    try:
        while i < len(ev):
            now = (time.monotonic() - t0) * 1000 if s else float('inf')
            chunk, switch = bytearray(), False
            while i < len(ev) and ev[i][0] <= now and not switch:
                chunk.append(ev[i][1])
                tail = (tail + bytes([ev[i][1]]))[-len(SWITCH):]
                switch = tail == SWITCH
                i += 1
            if chunk:
                sent[baud] += len(chunk)
                if s:
                    s.write(chunk)
                    late = max(late, now - ev[i - len(chunk)][0])
            if switch:
                if s:
                    s.flush()                 # last 9600-baud byte out before the change
                    time.sleep(0.005)
                    s.baudrate = 76800
                baud = 76800
                print('B7: now 76,800 baud', flush=True)
            if s:
                time.sleep(0.002)
        if s:
            s.flush()
    finally:
        if s:
            s.close()
    print(f'{len(ev)} bytes, {ev[-1][0] / 1000:.1f} s of recording; {sent[9600]} at 9600, '
          f'{sent[76800]} at 76,800' + (f'; worst lateness {late:.0f} ms' if s else ' (dry run)'))


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""
record_stream.py - record the board's serial output while a bot plays, for
replay on the display renderers (../screen/native, ../screen/tools/replay_serial.py).

    python dark-roast/board/record_stream.py dark-roast/screen/build/roast.txt [seconds]

Output: one byte per line, "<ms> <hex>", ms from power-on.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_dark_roast import FIRE, Bot, boot      # noqa: E402


def main():
    out, secs = sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 60
    b = boot(5.0)
    bot = Bot(b)
    bot.update()
    w = bot.world

    def press():
        bot.hold([FIRE]); bot.run(0.1); bot.hold([]); bot.run(0.4)
    press()
    while b.mcu.time() < secs and w.mode != 6:
        if w.mode in (3, 5):
            bot.hold([]); bot.run(2.5); press()
            continue
        bot.hold(bot.step())
        bot.run(0.04)
    bot.hold([]); bot.run(2.0)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, 'w') as f:
        for t, byte, _ in b.sci_out:
            f.write(f'{int(t * 1000)} {byte:02x}\n')
    print(f'{out}: {len(b.sci_out)} bytes, {b.mcu.time():.1f} s, ended in level {(w.level or 0) + 1}, mode {w.mode}')


if __name__ == '__main__':
    main()

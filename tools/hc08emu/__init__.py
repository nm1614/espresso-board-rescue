# SPDX-License-Identifier: GPL-3.0-or-later
"""HC08AZ (68HC08) emulator with models of two espresso machine boards.

    from hc08emu import Board2
    b = Board2(open('dark-roast/board/build/dark_roast.bin', 'rb').read())
    b.power_on()
    b.mcu.run(seconds=5)
    print(b.summary())
"""
from .boards import Board1, Board2
from .cpu08 import CPU08, insn_length
from .mcu_az import AZ

__all__ = ['Board1', 'Board2', 'CPU08', 'AZ', 'insn_length']

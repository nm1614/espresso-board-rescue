# Tools

| | |
|---|---|
| [t48/](t48) | Chip readers for the XGecu T48 programmer |
| [trace/](trace) | Circuit board tracing from photos |
| `emu.py`, `hc08emu/` | Emulator for the Motorola 68HC08AZ, with the parts around it on the two M29 Selectron boards |
| `dis08.py` | Disassembler for 68HC08 programs |

No firmware is included. Use these on a dump of a chip you own, and check what the law where you live allows.

## Emulator

Python 3, nothing else to install. By default it runs the game image, so build that first ([../dark-roast](../dark-roast)).

```
python tools/hc08emu/test_cpu.py                                 # self-test
python tools/emu.py board2 --seconds 5                           # the game
python tools/emu.py board2 --eprom my_dump.bin --bank 1 --rtc-mode flat
python tools/emu.py --help
```

`--rtc-mode` (`ok`, `flat`, `absent`) is how the clock chip fault in the write-up was reproduced. `--key`, `--flow` and `--input` press buttons, turn flow meters and set pins at chosen times. The board models cover what these two boards needed, not every feature of the chip.

## Disassembler

```
pip install capstone
python tools/dis08.py image.bin 0 out.asm summary.md             # bank 0 of a 128 KB image
```

It starts at the interrupt vectors, follows every branch and call, and marks what it can't reach as data. It expects a 32 KB bank at $8000-$FFFF. The register names are for the HC08AZ family.

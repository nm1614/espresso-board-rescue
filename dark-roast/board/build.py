#!/usr/bin/env python3
"""
build.py - compile DARK ROAST into a complete 128 KB image for a 27C010-type
chip (27C010 EPROM, or an SST39SF010A flash if the socket ties pin 31 to 5 V).

    python dark-roast/board/build.py               # Linux, or Windows with WSL

Needs SDCC 4.x (`sudo apt install sdcc`). On Windows it runs inside WSL's
default distribution; set WSL_DISTRO to use another one.

The image is made from nothing but this folder's source: it starts as all $FF,
and the same program goes into each of the chip's four 32 KB banks, so it does
not matter which one the board's DIP switch selects.

Output: build/dark_roast.bin and build/dark_roast.map
"""
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, 'build')
OUT = os.path.join(BUILD, 'dark_roast.bin')

CODE_LO, CODE_HI = 0x8000, 0xFDFF           # below everything that hides the EPROM
VEC_LO, VEC_RESET, VEC_TIMB_OVF = 0xFFCC, 0xFFFE, 0xFFE6
STACK_ROOM = 0x50                           # RAM kept free below $0450 for the stack
LEVELS = 7                                  # 4 maps, 3 of them used twice

COMPILE = r'''
set -e
cd build
sdas6808 -plosgff crt0.rel ../crt0.s
sdcc -mhc08 --opt-code-size --max-allocs-per-node 20000 -I. -c ../game.c -o game.rel
sdcc -mhc08 --out-fmt-ihx --code-loc 0x8000 --data-loc 0x0050 --xram-loc 0x0100 \
     --xram-size 0x0300 crt0.rel game.rel -o dark_roast.ihx
'''


def compile_():
    os.makedirs(BUILD, exist_ok=True)
    subprocess.run([sys.executable, os.path.join(HERE, 'make_levels.py'), str(LEVELS)], check=True)
    if shutil.which('sdcc'):
        subprocess.run(['bash', '-c', COMPILE], cwd=HERE, check=True)
    elif os.name == 'nt':
        drive, rest = os.path.splitdrive(HERE)
        wpath = '/mnt/' + drive[0].lower() + rest.replace('\\', '/')
        distro = ['-d', os.environ['WSL_DISTRO']] if os.environ.get('WSL_DISTRO') else []
        subprocess.run(['wsl', *distro, '--', 'bash', '-c', f'cd "{wpath}" && {COMPILE}'], check=True)
    else:
        sys.exit('sdcc not found (sudo apt install sdcc)')


def read_ihx(path):
    data = {}
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line.startswith(':'):
                continue
            raw = bytes.fromhex(line[1:])
            n, addr, typ = raw[0], (raw[1] << 8) | raw[2], raw[3]
            if sum(raw) & 0xFF:
                sys.exit(f'bad checksum in {path}: {line}')
            if typ == 0:
                for i in range(n):
                    if addr + i in data:
                        sys.exit(f'{path}: two things at ${addr + i:04X}')
                    data[addr + i] = raw[4 + i]
            elif typ == 1:
                break
            else:
                sys.exit(f'unsupported HEX record type {typ}')
    return data


def symbol(text, name):
    m = re.search(r'^\s*(?:[A-Z]:)?\s*([0-9A-Fa-f]{8})\s+' + re.escape(name) + r'\s', text, re.M)
    return int(m.group(1), 16) if m else sys.exit(f'{name} not found in the map file')


def main():
    compile_()
    prog = read_ihx(os.path.join(BUILD, 'dark_roast.ihx'))
    with open(os.path.join(BUILD, 'dark_roast.map')) as f:
        text = f.read()
    lo, hi = min(prog), max(prog)
    if lo < CODE_LO or hi > CODE_HI:
        sys.exit(f'program spans ${lo:04X}-${hi:04X}, outside ${CODE_LO:04X}-${CODE_HI:04X}')
    seg = {n: int(v, 16) for v, n in re.findall(r'([0-9A-Fa-f]{8})  l_(DSEG|OSEG|XSEG)', text)}
    dp, xram = seg['DSEG'] + seg.get('OSEG', 0), seg['XSEG']
    if dp > 0xB0 or 0x100 + xram > 0x450 - STACK_ROOM:
        sys.exit(f'RAM overflow: {seg}')

    bank = bytearray(b'\xff' * 0x8000)
    for a, v in prog.items():
        bank[a - 0x8000] = v
    vec = {a: symbol(text, '__spurious') for a in range(VEC_LO, 0x10000, 2)}
    vec[VEC_RESET] = symbol(text, '__entry')
    vec[VEC_TIMB_OVF] = symbol(text, '_keypad_isr')
    for a, t in vec.items():
        bank[a - 0x8000], bank[a - 0x7FFF] = t >> 8, t & 0xFF
    with open(OUT, 'wb') as f:
        f.write(bytes(bank) * 4)
    print(f'program ${lo:04X}-${hi:04X} ({len(prog)} bytes); RAM: direct page {dp} of 176, '
          f'other {xram} of {0x350 - STACK_ROOM}\nwrote {os.path.relpath(OUT)}')


if __name__ == '__main__':
    main()

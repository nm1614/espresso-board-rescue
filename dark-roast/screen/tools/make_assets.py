#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""make_assets.py - generates core/assets.c / assets.h:

  fonts    DejaVu Sans Bold / Sans Mono Bold (free licence), anti-aliased,
           4 bits per pixel, ASCII 32-126
  walls    64x64 RGB565 textures: stone, sacks, pipes, door, exit
  sprites  64x64 RGB565 with a colour key (0xF81F = transparent):
           the burnt-bean enemy (walk 1/2, shoot, hurt, dead 1/2), items
           (espresso health, bean ammo, bean bag), the portafilter weapon
           (idle, firing)
  levels   maps and names from ../board/build/levels.json (run ../board/build.py first)

Everything is drawn here in code (no image files), so it can be regenerated
and tweaked. Run on Linux or WSL (needs python3-pil, python3-numpy, fonts-dejavu-core):
    python3 dark-roast/screen/tools/make_assets.py
"""
import json
import math
import os
import random

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, '..'))
CORE = os.path.join(ROOT, 'core')
PREVIEW = os.path.join(ROOT, 'build', 'assets_preview.png')
DJ = '/usr/share/fonts/truetype/dejavu/'
KEY = 0xF81F
rnd = random.Random(5348)

FONTS = [  # name, file, pixel size, characters (default all)
    ('f_sans8', 'DejaVuSans-Bold.ttf', 8), ('f_sans10', 'DejaVuSans-Bold.ttf', 10),
    ('f_sans12', 'DejaVuSans-Bold.ttf', 12), ('f_sans16', 'DejaVuSans-Bold.ttf', 16),
    ('f_sans22', 'DejaVuSans-Bold.ttf', 22), ('f_sans34', 'DejaVuSansCondensed-Bold.ttf', 34),
    ('f_mono12', 'DejaVuSansMono-Bold.ttf', 12), ('f_mono16', 'DejaVuSansMono-Bold.ttf', 16),
]


# ------------------------------------------------------------------ fonts
def make_font(name, path, size, only=None):
    f = ImageFont.truetype(DJ + path, size)
    asc, desc = f.getmetrics()
    glyphs, bits = [], bytearray()
    for code in range(32, 127):
        ch = '\u00b0' if code == ord('^') else chr(code)        # '^' prints a degree sign
        l, t, r, b = f.getbbox(ch)
        adv = round(f.getlength(ch))
        w, h = max(0, r - l), max(0, b - t)
        if only and ch not in only:
            w = h = 0
        img = Image.new('L', (max(1, w), max(1, h)), 0)
        if w and h:
            ImageDraw.Draw(img).text((-l, -t), ch, font=f, fill=255)
        a = np.array(img, dtype=np.uint16)
        off = len(bits)
        nib = []
        for y in range(h):
            for x in range(w):
                nib.append(int(a[y, x] * 15 + 127) // 255)
        if len(nib) % 2:
            nib.append(0)
        for i in range(0, len(nib), 2):
            bits.append(nib[i] << 4 | nib[i + 1])
        glyphs.append((w, h, adv, l, t, off))
    return {'name': name, 'height': asc + desc, 'ascent': asc, 'glyphs': glyphs, 'bits': bits}


# ------------------------------------------------------------------- art
def rgb565(c):
    r, g, b = int(c[0]), int(c[1]), int(c[2])
    return (r >> 3) << 11 | (g >> 2) << 5 | (b >> 3)


def to565(img, keyed=False):
    a = np.array(img.convert('RGBA'), dtype=np.int32)
    out = []
    for y in range(a.shape[0]):
        for x in range(a.shape[1]):
            r, g, b, al = a[y, x]
            if keyed and al < 128:
                out.append(KEY)
            else:
                v = rgb565((r, g, b))
                out.append(0xF81E if v == KEY else v)
    return out


def noise(w, h, scale, seed):
    r = np.random.RandomState(seed)
    small = r.rand(max(2, h // scale), max(2, w // scale))
    img = Image.fromarray((small * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC)
    return np.array(img, dtype=np.float32) / 255


def shade(img, arr_mul):
    a = np.array(img, dtype=np.float32)
    a[..., :3] *= arr_mul[..., None]
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), img.mode)


def wall_stone():
    img = Image.new('RGB', (64, 64), (58, 56, 60))
    d = ImageDraw.Draw(img)
    n = noise(64, 64, 4, 1) * 0.35 + noise(64, 64, 1, 2) * 0.25
    rows = [(0, 16), (16, 32), (32, 48), (48, 64)]
    for i, (y0, y1) in enumerate(rows):
        x = -rnd.randint(4, 18) if i % 2 else 0
        while x < 64:
            w = rnd.randint(18, 28)
            base = rnd.randint(96, 128)
            col = (base, base - 4, base + 6)
            d.rectangle([x + 1, y0 + 1, x + w - 1, y1 - 1], fill=col)
            d.line([x + 1, y0 + 1, x + w - 1, y0 + 1], fill=tuple(min(255, c + 34) for c in col))
            d.line([x + 1, y0 + 1, x + 1, y1 - 1], fill=tuple(min(255, c + 20) for c in col))
            d.line([x + 1, y1 - 1, x + w - 1, y1 - 1], fill=tuple(c - 40 for c in col))
            d.line([x + w - 1, y0 + 1, x + w - 1, y1 - 1], fill=tuple(c - 30 for c in col))
            x += w
    return shade(img, 0.8 + n)


def wall_sacks():
    img = Image.new('RGB', (64, 64), (40, 26, 16))
    d = ImageDraw.Draw(img)
    for row, y0 in enumerate((0, 21, 42)):
        off = 0 if row % 2 == 0 else -16
        for x0 in range(off, 64, 32):
            d.rounded_rectangle([x0 + 1, y0 + 1, x0 + 31, y0 + 21], radius=7, fill=(150, 112, 66))
            d.rounded_rectangle([x0 + 3, y0 + 3, x0 + 29, y0 + 9], radius=4, fill=(176, 136, 84))
            d.line([x0 + 4, y0 + 19, x0 + 28, y0 + 19], fill=(98, 70, 40))
            d.rectangle([x0 + 10, y0 + 11, x0 + 22, y0 + 15], fill=(160, 40, 36))   # stamp
            d.line([x0 + 12, y0 + 13, x0 + 20, y0 + 13], fill=(220, 190, 140))
    weave = np.fromfunction(lambda y, x: 0.92 + 0.08 * (((x + y) % 2).astype(int) ^ ((x // 2 + y // 2) % 2).astype(int)), (64, 64))
    return shade(img, weave * (0.85 + noise(64, 64, 8, 3) * 0.3))


def wall_pipes():
    img = Image.new('RGB', (64, 64), (44, 48, 52))
    d = ImageDraw.Draw(img)
    for y in (0, 32):
        d.rectangle([0, y, 63, y + 31], outline=(30, 32, 36), fill=(56, 60, 66))
        for x in (4, 59):
            d.ellipse([x - 2, y + 3, x + 1, y + 6], fill=(120, 124, 130))
            d.ellipse([x - 2, y + 25, x + 1, y + 28], fill=(120, 124, 130))
    for px, w in ((14, 10), (34, 7), (48, 9)):
        for i in range(w):
            k = 1 - abs(i - w / 2 + 0.5) / (w / 2)
            c = (int(110 + 110 * k), int(60 + 70 * k), int(30 + 40 * k))
            d.line([px + i, 0, px + i, 63], fill=c)
        for y in (10, 42):
            d.rectangle([px - 1, y, px + w, y + 4], fill=(150, 150, 156))
            d.line([px - 1, y, px + w, y], fill=(210, 210, 216))
    return shade(img, 0.85 + noise(64, 64, 6, 4) * 0.3)


def wall_door():
    img = Image.new('RGB', (64, 64), (70, 74, 80))
    d = ImageDraw.Draw(img)
    for i in range(64):
        k = 0.8 + 0.25 * math.sin(i / 64 * math.pi)
        d.line([i, 0, i, 63], fill=(int(92 * k), int(98 * k), int(106 * k)))
    d.rectangle([0, 0, 63, 63], outline=(40, 42, 46), width=2)
    d.rectangle([6, 6, 57, 26], outline=(52, 56, 60))
    d.rectangle([6, 36, 57, 57], outline=(52, 56, 60))
    for x in range(-8, 72, 8):                  # hazard stripe
        d.polygon([(x, 28), (x + 4, 28), (x + 8, 34), (x + 4, 34)], fill=(230, 180, 30))
    d.rectangle([0, 28, 63, 34], outline=(30, 30, 30))
    d.ellipse([26, 10, 38, 22], fill=(60, 34, 20))                 # bean emblem
    d.arc([28, 11, 36, 21], 250, 110, fill=(150, 100, 60), width=1)
    for x, y in ((4, 4), (59, 4), (4, 59), (59, 59), (4, 31), (59, 31)):
        d.ellipse([x - 2, y - 2, x + 1, y + 1], fill=(150, 154, 160))
    return img


def wall_exit():
    img = wall_stone()
    d = ImageDraw.Draw(img)
    d.rectangle([8, 14, 55, 34], fill=(10, 40, 14), outline=(30, 30, 30))
    f = ImageFont.truetype(DJ + 'DejaVuSans-Bold.ttf', 13)
    glow = Image.new('L', (64, 64), 0)
    ImageDraw.Draw(glow).text((32, 24), 'EXIT', font=f, fill=255, anchor='mm')
    blur = glow.filter(ImageFilter.GaussianBlur(2))
    a = np.array(img, dtype=np.float32)
    g, s = np.array(blur, dtype=np.float32) / 255, np.array(glow, dtype=np.float32) / 255
    a[..., 1] += g * 120
    a[..., 0] += g * 20
    a = a * (1 - s[..., None]) + np.array([150, 255, 150]) * s[..., None]
    img = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(img)
    d.polygon([(28, 40), (36, 40), (36, 37), (42, 43), (36, 49), (36, 46), (28, 46)], fill=(90, 230, 110))
    return img


def bean_enemy(frame):
    """64x64 burnt coffee bean with arms and legs. frame: walk1 walk2 shoot hurt dead1 dead2"""
    img = Image.new('RGBA', (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if frame.startswith('dead'):
        k = 1 if frame == 'dead1' else 2
        if k == 1:
            d.ellipse([12, 34, 52, 62], fill=(52, 30, 18, 255))
            d.line([18, 46, 46, 50], fill=(20, 10, 6, 255), width=3)
            d.line([24, 40, 28, 52], fill=(90, 50, 26, 255), width=1)
        else:
            for _ in range(70):
                x, y = rnd.gauss(32, 10), rnd.gauss(58, 2.5)
                c = rnd.choice([(40, 24, 14), (62, 38, 22), (28, 16, 10), (90, 58, 30)])
                d.ellipse([x - 2, y - 1.5, x + 2, y + 1.5], fill=c + (255,))
        return img
    leg = 3 if frame == 'walk1' else -3 if frame == 'walk2' else 0
    for sx, dl in ((24, leg), (40, -leg)):                                 # legs
        d.line([sx, 50, sx + dl, 61], fill=(30, 18, 10, 255), width=4)
        d.ellipse([sx + dl - 4, 59, sx + dl + 4, 63], fill=(20, 12, 8, 255))
    arm_y = 30 if frame != 'shoot' else 26
    d.line([12, 32, 4, arm_y + 8], fill=(30, 18, 10, 255), width=4)
    d.line([52, 32, 60, arm_y + 8 if frame != 'shoot' else 24], fill=(30, 18, 10, 255), width=4)
    body = Image.new('RGBA', (64, 64), (0, 0, 0, 0))
    bd = ImageDraw.Draw(body)
    bd.ellipse([12, 6, 52, 54], fill=(78, 44, 24, 255))
    a = np.array(body, dtype=np.float32)
    yy, xx = np.mgrid[0:64, 0:64]
    light = np.clip(1.25 - np.hypot(xx - 24, yy - 16) / 34, 0.45, 1.25)
    a[..., :3] *= light[..., None]
    body = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), 'RGBA')
    img = Image.alpha_composite(img, body)
    d = ImageDraw.Draw(img)
    d.arc([22, 4, 42, 56], 300, 60, fill=(26, 12, 6, 255), width=3)        # the crease
    d.arc([24, 6, 40, 54], 300, 60, fill=(120, 70, 36, 255), width=1)
    eye = (255, 150, 30, 255) if frame != 'hurt' else (255, 255, 255, 255)
    for ex in (24, 40):
        d.polygon([(ex - 6, 20), (ex + 5, 23), (ex + 4, 27), (ex - 5, 26)], fill=eye)
        d.line([ex - 7, 17, ex + 6, 21], fill=(20, 8, 4, 255), width=2)        # angry brow
        d.rectangle([ex - 1, 23, ex + 1, 25], fill=(40, 10, 0, 255))
    if frame == 'shoot':
        d.ellipse([24, 34, 40, 44], fill=(255, 210, 120, 255))
        d.ellipse([27, 36, 37, 42], fill=(255, 250, 220, 255))
    else:
        d.arc([24, 32, 40, 44], 200, 340, fill=(20, 8, 4, 255), width=2)
    if frame == 'hurt':
        a = np.array(img, dtype=np.float32)
        m = a[..., 3] > 0
        a[m, 0] = np.clip(a[m, 0] * 0.6 + 140, 0, 255)
        img = Image.fromarray(a.astype(np.uint8), 'RGBA')
    return img


def item(kind):
    img = Image.new('RGBA', (32, 32), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if kind == 'health':                    # a green espresso cup with a white cross
        d.ellipse([3, 25, 29, 31], fill=(230, 226, 220, 255))
        d.polygon([(6, 12), (26, 12), (23, 28), (9, 28)], fill=(24, 132, 70, 255))
        d.line([6, 12, 26, 12], fill=(120, 214, 150, 255))
        d.arc([22, 14, 30, 22], 270, 90, fill=(24, 132, 70, 255), width=2)
        d.rectangle([14, 15, 18, 25], fill=(255, 255, 255, 255))
        d.rectangle([11, 18, 21, 22], fill=(255, 255, 255, 255))
        for i, x in enumerate((11, 16, 21)):
            d.arc([x - 2, 2 + i % 2, x + 2, 10], 90, 270, fill=(255, 255, 255, 170), width=1)
    elif kind == 'ammo':                    # a crate of beans
        d.rectangle([4, 14, 28, 30], fill=(120, 80, 40, 255), outline=(60, 36, 18, 255))
        d.line([4, 22, 28, 22], fill=(70, 44, 22, 255))
        for x, y in ((9, 10), (15, 8), (21, 10), (12, 13), (18, 12)):
            d.ellipse([x - 3, y - 4, x + 3, y + 4], fill=(70, 40, 20, 255))
            d.line([x, y - 3, x, y + 3], fill=(30, 16, 8, 255))
        d.rectangle([10, 24, 22, 28], fill=(230, 190, 60, 255))
    else:                                   # bean bag with a gold bean
        d.polygon([(6, 30), (26, 30), (28, 14), (22, 8), (10, 8), (4, 14)], fill=(170, 130, 80, 255))
        d.line([10, 9, 22, 9], fill=(110, 80, 46, 255), width=2)
        d.ellipse([10, 15, 22, 27], fill=(240, 190, 50, 255))
        d.line([16, 16, 16, 26], fill=(150, 100, 20, 255), width=1)
    return img


def weapon(firing):
    """96x72: the portafilter blaster held from below."""
    img = Image.new('RGBA', (96, 72), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if firing:
        for r, c in ((30, (255, 255, 255, 110)), (22, (255, 250, 230, 180)), (13, (255, 255, 255, 240))):
            d.ellipse([48 - r, 16 - r * 0.8, 48 + r, 16 + r * 0.8], fill=c)
    d.polygon([(38, 72), (58, 72), (54, 44), (42, 44)], fill=(30, 22, 18, 255))       # handle
    d.line([42, 46, 39, 71], fill=(70, 56, 46, 255), width=2)
    d.ellipse([28, 26, 68, 46], fill=(150, 154, 160, 255))                           # basket
    d.ellipse([30, 26, 66, 40], fill=(210, 214, 220, 255))
    d.ellipse([36, 28, 60, 36], fill=(60, 36, 20, 255))                              # coffee puck
    d.rectangle([44, 18, 52, 30], fill=(170, 174, 180, 255))                         # spout
    d.rectangle([45, 18, 47, 30], fill=(230, 232, 236, 255))
    if firing:
        d.ellipse([41, 10, 55, 22], fill=(255, 255, 255, 255))
    return img


def floor_tex():
    """concrete floor slabs, 2 x 2 per tile, with grout and stains"""
    img = Image.new('RGB', (64, 64), (70, 64, 58))
    d = ImageDraw.Draw(img)
    for y0 in (0, 32):
        for x0 in (0, 32):
            b = rnd.randint(74, 92)
            d.rectangle([x0 + 1, y0 + 1, x0 + 30, y0 + 30], fill=(b, b - 6, b - 12))
            d.line([x0 + 1, y0 + 1, x0 + 30, y0 + 1], fill=(b + 14, b + 8, b + 2))
    img = shade(img, 0.8 + noise(64, 64, 3, 7) * 0.25 + noise(64, 64, 1, 8) * 0.12)
    d = ImageDraw.Draw(img)
    for _ in range(3):                      # coffee stains
        x, y, r = rnd.randint(6, 58), rnd.randint(6, 58), rnd.randint(3, 6)
        d.ellipse([x - r, y - r, x + r, y + r], outline=(52, 36, 24))
    return img


def ceil_tex():
    """dark timber planks with a beam"""
    img = Image.new('RGB', (64, 64), (34, 24, 18))
    d = ImageDraw.Draw(img)
    for i, x0 in enumerate(range(0, 64, 8)):
        b = rnd.randint(36, 50)
        d.rectangle([x0, 0, x0 + 7, 63], fill=(b + 8, b - 2, b - 10))
        d.line([x0 + 7, 0, x0 + 7, 63], fill=(18, 12, 8))
    d.rectangle([0, 28, 63, 35], fill=(56, 40, 28))
    d.line([0, 28, 63, 28], fill=(78, 58, 40))
    d.line([0, 35, 63, 35], fill=(16, 10, 6))
    return shade(img, 0.85 + noise(64, 64, 2, 9) * 0.3)


# ------------------------------------------------------------------ output
def c_array(name, data, ctype='uint16_t', per=16):
    lines = [f'const {ctype} {name}[{len(data)}] = {{']
    for i in range(0, len(data), per):
        if ctype == 'uint8_t':
            lines.append('  ' + ','.join(str(v) for v in data[i:i + per]) + ',')
        else:
            lines.append('  ' + ','.join(f'0x{v:04X}' for v in data[i:i + per]) + ',')
    lines.append('};')
    return '\n'.join(lines)


def main():
    os.makedirs(CORE, exist_ok=True)
    os.makedirs(os.path.dirname(PREVIEW), exist_ok=True)
    c = ['/* generated by tools/make_assets.py: do not edit.',
         ' * The fonts are rendered from DejaVu Sans: see LICENSES/DejaVu.txt */',
         '#include "assets.h"', '']
    h = ['/* generated by tools/make_assets.py: do not edit.',
         ' * The fonts are rendered from DejaVu Sans: see LICENSES/DejaVu.txt */',
         '#ifndef ASSETS_H', '#define ASSETS_H', '#include <stdint.h>', '',
         'typedef struct { uint8_t w, h, adv; int8_t xo, yo; uint32_t off; } glyph_t;',
         'typedef struct { uint8_t height, ascent; const glyph_t *g; const uint8_t *bits; } font_t;',
         '#define ART_KEY 0xF81F', '']
    for name, *spec in FONTS:
        f = make_font(name, *spec)
        c.append(f'static const glyph_t {name}_g[95] = {{')
        c.append('  ' + ','.join(f'{{{w},{hh},{a},{xo},{yo},{o}}}' for w, hh, a, xo, yo, o in f['glyphs']) + '};')
        c.append(c_array(f'{name}_bits', list(f['bits']), 'static const uint8_t', 32).replace('const static const', 'static const').replace('const static', 'static'))
        c.append(f'const font_t {name} = {{{f["height"]},{f["ascent"]},{name}_g,{name}_bits}};')
        h.append(f'extern const font_t {name};')
    walls = [wall_stone(), wall_sacks(), wall_pipes(), wall_door(), wall_exit()]
    enemy = [bean_enemy(k) for k in ('walk1', 'walk2', 'shoot', 'hurt', 'dead1', 'dead2')]
    items = [item(k) for k in ('health', 'ammo', 'beans')]
    weap = [weapon(False), weapon(True)]
    data = []
    for w in walls:
        data += to565(w)
    c.append(c_array('art_walls', data))
    h.append('extern const uint16_t art_walls[5 * 64 * 64];   /* stone sacks pipes door exit; [t][x * 64 + y] column-major */')
    # walls are stored column-major so the raycaster reads a column in order
    data = []
    for w in walls:
        a = to565(w)
        data += [a[y * 64 + x] for x in range(64) for y in range(64)]
    c[-1] = c_array('art_walls', data)
    data = []
    for e in enemy:
        a = to565(e, True)
        data += [a[y * 64 + x] for x in range(64) for y in range(64)]
    c.append(c_array('art_enemy', data))
    h.append('extern const uint16_t art_enemy[6 * 64 * 64];   /* walk1 walk2 shoot hurt dead1 dead2, column-major */')
    data = []
    for it in items:
        a = to565(it, True)
        data += [a[y * 32 + x] for x in range(32) for y in range(32)]
    c.append(c_array('art_items', data))
    h.append('extern const uint16_t art_items[3 * 32 * 32];   /* health ammo beans, column-major */')
    data = []
    for wp in weap:
        data += to565(wp, True)
    c.append(c_array('art_weapon', data))
    h.append('extern const uint16_t art_weapon[2 * 96 * 72];  /* idle firing, row-major */')
    lv = json.load(open(os.path.join(ROOT, '..', 'board', 'build', 'levels.json')))
    c.append('const char *const level_names[] = {' + ','.join('"' + l['name'] + '"' for l in lv) + '};')
    c.append(f'const uint8_t level_count = {len(lv)};')
    codes = {'.': 0, '#': 1, 'B': 2, 'M': 3, 'D': 4, 'X': 5}
    maps, starts = [], []
    for l in lv:
        for y, row in enumerate(l['rows']):
            for x, ch in enumerate(row):
                maps.append(codes.get(ch, 0))
                if ch in '>v<^':
                    starts += [x, y, {'>': 0, 'v': 64, '<': 128, '^': 192}[ch]]
    c.append(c_array('level_maps', maps, 'uint8_t', 16).replace('const uint8_t level_maps', 'const uint8_t level_maps'))
    c.append(c_array('level_starts', starts, 'uint8_t', 3))
    h.append('extern const uint8_t level_maps[];     /* [level][y][x] 16 x 16 tile codes */')
    h.append('extern const uint8_t level_starts[];   /* [level]: x, y, angle 0-255 */')
    c.append(c_array('art_floor', to565(floor_tex())))
    c.append(c_array('art_ceil', to565(ceil_tex())))
    h.append('extern const uint16_t art_floor[64 * 64], art_ceil[64 * 64];   /* row-major */')
    h.append('extern const char *const level_names[];')
    h.append('extern const uint8_t level_count;')
    h += ['', '#endif']
    with open(os.path.join(CORE, 'assets.c'), 'w', newline='\n') as fh:
        fh.write('\n'.join(c) + '\n')
    with open(os.path.join(CORE, 'assets.h'), 'w', newline='\n') as fh:
        fh.write('\n'.join(h) + '\n')
    # preview sheet, 3x
    sheet = Image.new('RGB', (64 * 7, 64 * 3), (255, 0, 255))
    for i, w in enumerate(walls):
        sheet.paste(w, (i * 64, 0))
    for i, e in enumerate(enemy):
        sheet.paste(e, (i * 64, 64), e)
    for i, it in enumerate(items):
        sheet.paste(it, (i * 32, 128), it)
    for i, wp in enumerate(weap):
        sheet.paste(wp, (110 + i * 100, 120), wp)
    sheet.resize((sheet.width * 2, sheet.height * 2), Image.NEAREST).save(PREVIEW)
    print('wrote core/assets.c, core/assets.h, build/assets_preview.png')


if __name__ == '__main__':
    main()

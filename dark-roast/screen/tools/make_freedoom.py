#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""make_freedoom.py - converts art from Freedoom (freedoom.github.io, BSD
licence, see LICENSES/Freedoom.txt) into core/assets_fb.c: walls, floors, sky,
the weapon, two pickups and the status bar. The monsters are brew_cast.py's
coffee crew, and the gold cup and the title picture are drawn here.

    python3 make_freedoom.py <freedoom2.wad>          # release 0.13.0; needs Pillow, numpy

Pictures stay in the WAD's 256 colours, one byte a pixel, stored by columns
(the title and floors by rows). FD_KEY is transparent."""
import os
import struct
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
KEY = 255
# per theme: walls for tile codes 1, 2, 3; door; floor; ceiling
THEMES = [('STARTAN3 COMPUTE3 TEKWALL1', 'BIGDOOR2', 'FLOOR4_8', 'CEIL3_5'),
          ('BROWN1 TEKBRON1 PIPEWAL1', 'BIGDOOR4', 'FLOOR7_1', 'CEIL5_1'),
          ('MARBLE1 GSTONE1 MARBLE2', 'BIGDOOR6', 'DEM1_6', 'CEIL5_2'),
          ('SP_HOT1 SKIN2 ROCK3', 'BIGDOOR6', 'RROCK05', 'RROCK13')]
# the coffee version is for children too: no skulls, blood, flesh, lava or red
# gloom. The last two themes are a mossy cellar and a brick-and-panel coffee house.
BREW_THEMES = THEMES[:2] + [('MARBLE1 GSTONE1 BSTONE1', 'BIGDOOR3', 'FLAT1_1', 'CEIL5_2'),
                            ('PANEL1 BRICK7 BRICK12', 'BIGDOOR5', 'FLAT5_1', 'CEIL1_1')]
ITEMS = ['MEDIA0', 'SBOXA0', 'SOULA0']
GUN = ['SHTGA0', 'SHTGB0', 'SHTGC0', 'SHTGD0', 'SHTFA0', 'SHTFB0']
NNAMES = 24


class Wad:
    def __init__(s,p):
        s.d=open(p,'rb').read(); _,n,o=struct.unpack('<4sii',s.d[:12]); s.l=[]
        for i in range(n):
            a,b,c=struct.unpack('<ii8s',s.d[o+16*i:o+16*i+16]); s.l.append((c.split(b'\0')[0].decode('latin1').upper(),a,b))
        s.ix={}
        for k,a,b in s.l: s.ix[k]=(a,b)
    def lump(s,n): a,b=s.ix[n]; return s.d[a:a+b]
    def pal(s): return np.frombuffer(s.lump('PLAYPAL')[:768],np.uint8).reshape(256,3)
    def pic(s,n):   # -> RGBA array, (left, top)
        d=s.lump(n); w,h,l,t=struct.unpack('<hhhh',d[:8]); o=np.zeros((h,w,4),np.uint8); P=s.pal()
        for x in range(w):
            p=struct.unpack('<i',d[8+4*x:12+4*x])[0]
            while d[p]!=255:
                y,c=d[p],d[p+1]
                for k in range(c):
                    if y+k<h: o[y+k,x,:3]=P[d[p+3+k]]; o[y+k,x,3]=255
                p+=c+4
        return o,(l,t)
    def flat(s,n): return s.pal()[np.frombuffer(s.lump(n),np.uint8)[:4096].reshape(64,64)]
    def textures(s):
        d=s.lump('PNAMES'); n=struct.unpack('<i',d[:4])[0]; pn=[d[4+8*i:12+8*i].split(b'\0')[0].decode().upper() for i in range(n)]
        r={}
        for T in ('TEXTURE1','TEXTURE2'):
            if T not in s.ix: continue
            d=s.lump(T); n=struct.unpack('<i',d[:4])[0]
            for o in struct.unpack(f'<{n}i',d[4:4+4*n]):
                nm=d[o:o+8].split(b'\0')[0].decode(); w,h=struct.unpack('<hh',d[o+12:o+16]); c=struct.unpack('<h',d[o+20:o+22])[0]
                r[nm]=(w,h,[struct.unpack('<hhh',d[o+22+10*i:o+28+10*i]) for i in range(c)],pn)
        return r
    def tex(s,n):
        w,h,ps,pn=s.textures()[n]; o=np.zeros((h,w,3),np.uint8)
        for x,y,i in ps:
            a,_=s.pic(pn[i])
            for yy in range(a.shape[0]):
                for xx in range(a.shape[1]):
                    if a[yy,xx,3] and 0<=y+yy<h and 0<=x+xx<w: o[y+yy,x+xx]=a[yy,xx,:3]
        return o


PUNS = ['Grounds Zero', 'Brew-tal Depot', 'Steam Punked', 'Bean There', 'Drip Tunnels', 'Mug Shot Labs',
        'Pour Decisions', 'The Daily Grind', 'Latte Trouble', 'Espresso Yourself', 'Deja Brew', 'Land of Decaf',
        'Toast of the Town', 'Tamper Proof', 'Hot Water', 'The Last Drop']


def brew_title(w):
    """320 x 200: a stormy brown Freedoom sky, and the whole grumpy cast in it"""
    import brew_cast as bc
    sky = np.asarray(Image.fromarray(np.concatenate([w.tex('SKY1')] * 2, 1)[:, :320]).resize((320, 150)))
    im = Image.new('RGB', (320, 200))
    im.paste(Image.fromarray(sky), (0, 0))
    rock = Image.fromarray(np.tile(w.flat('FLAT1_1'), (2, 5, 1))[:, :320])
    im.paste(rock.crop((0, 0, 320, 52)), (0, 148))
    im = im.convert('RGBA')

    def put(ch, x, foot):
        im.alpha_composite(ch, (int(x - ch.width / 2), int(foot - ch.height * bc.GY / bc.H)))
    put(bc.mug(1.3, 1, 1, 'calm'), 40, 176)
    put(bc.portafilter(1.35, 1, 2, 'calm'), 277, 177)
    put(bc.mug(1.55, 0, 3, 'yell'), 98, 190)
    put(bc.portafilter(1.55, 0, 1, 'calm'), 220, 191)
    put(bc.bean(1.75, 0, 0, 'yell'), 160, 197)
    dj = '/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf'
    k = 4
    m = Image.new('L', (320 * k, 56 * k), 0)
    ImageDraw.Draw(m).text((160 * k, 28 * k), 'DARK ROAST', font=ImageFont.truetype(dj, 44 * k), fill=255, anchor='mm')
    fat = m.filter(ImageFilter.MaxFilter(17)).resize((320, 56), Image.LANCZOS)
    m = m.resize((320, 56), Image.LANCZOS)
    g = np.zeros((56, 320, 3), np.uint8)
    for y in range(56):                               # steel above, crema below
        t = min(1, max(0, (y - 12) / 32))
        g[y] = [int(a + (b - a) * (t * 2 if t < .5 else t * 2 - 1)) for a, b in
                (zip((250, 250, 255), (110, 110, 120)) if t < .5 else zip((255, 220, 110), (205, 110, 30)))]
    im.paste((20, 8, 6), (0, 2), fat)
    im.paste(Image.fromarray(g), (0, 0), m)
    d = ImageDraw.Draw(im)
    f = ImageFont.truetype(dj, 11)
    for dx, dy, c in ((1, 1, (0, 0, 0)), (0, 0, (255, 236, 190))):
        d.text((160 + dx, 57 + dy), 'THEY WOKE UP BEFORE YOUR COFFEE', font=f, fill=c, anchor='mm')
    return np.asarray(im.convert('RGB'))


def gold_cup():
    """the treasure: a golden cup on its saucer, in place of Freedoom's golden skull"""
    k = 8
    im = Image.new('RGBA', (30 * k, 26 * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)

    def e(x, y, rx, ry, c):
        d.ellipse([(x - rx) * k, (y - ry) * k, (x + rx) * k, (y + ry) * k], fill=c)
    e(14, 22, 13, 3.4, (120, 76, 16)); e(14, 21, 13, 3.2, (235, 180, 60)); e(14, 20.6, 8, 1.6, (170, 112, 28))
    e(23, 11.5, 5, 5, (190, 130, 34)); e(23, 11.5, 2.6, 2.6, (0, 0, 0, 0))
    for x in range(4 * k, 24 * k):                    # the bowl, lit from the left
        t = (x / k - 14) / 10
        h = 13 * (1 - t * t) ** .5 if abs(t) < 1 else 0
        l = max(.5, 1.08 - .55 * abs(t + .4))
        d.line([x, 7 * k, x, (7 + h) * k], fill=(int(min(255, 245 * l)), int(min(255, 190 * l)), int(62 * l), 255))
    e(14, 7, 10, 2.8, (255, 226, 130)); e(14, 7.3, 8.4, 2, (92, 50, 22)); e(12, 7, 3.4, .8, (190, 124, 62))
    return im.resize((30, 26), Image.LANCZOS)


def warm(im):
    """red paint -> amber"""
    a = im.copy()
    v = a[..., :3].max(-1).astype(float)
    pale = a[..., 1:3].min(-1) / 255.0
    red = a[..., 0] > a[..., 1] * 1.3
    for c, f in enumerate((1, .70, .20)):
        a[..., c][red] = (v * (f + (1 - f) * pale))[red]
    return a


def main():
    w = Wad(sys.argv[1])
    P = w.pal().astype(int)

    def q(rgb):                                   # RGB image -> palette indices, never KEY
        a = np.asarray(rgb).astype(int)[..., :3]
        u, inv = np.unique(a.reshape(-1, 3), axis=0, return_inverse=True)
        d = ((u[:, None, :] - P[None, :KEY, :]) ** 2).sum(-1)
        return d.argmin(1).astype(np.uint8)[inv.reshape(-1)].reshape(a.shape[:2])

    def spr(n):
        a, (l, t) = w.pic(n)
        if n[:5] in ('SHTFA', 'SHTFB', 'STTNU', 'STTPR'):
            a = warm(a)
        i = q(a)
        i[a[..., 3] == 0] = KEY
        return i, l, t

    def side(n):                                  # frame + rotation: A1, A2A8, A0...
        for k in w.ix:
            if k[:5] == n and k[5:6] in ('1', '0'):
                return k
        sys.exit(f'no sprite {n}')

    def wall(n):                                  # any texture -> 128 x 128
        a = w.tex(n)
        a = np.concatenate([a] * (-(-128 // a.shape[1])), 1)[:, :128]
        if a.shape[0] < 128:
            a = np.asarray(Image.fromarray(a).resize((128, 128), Image.LANCZOS))
        a = a[:128].copy()
        if n in ('MARBLE1', 'GSTONE1'):  # rusty red specks -> moss
            r = a[..., 0] > a[..., 1] * 1.08
            a[r] = (a[r][:, 1:2] * np.array([.95, 1, .72])).astype(np.uint8)
        return a

    data, spritetab, pics = bytearray(), [], {}

    def add(n):
        if n not in pics:
            i, l, t = spr(n)
            pics[n] = len(spritetab)
            spritetab.append((i.shape[1], i.shape[0], l, t, len(data), n))
            data.extend(i.T.tobytes())
        return pics[n]

    def add_img(im, n, gx, gy):                   # a drawn RGBA picture, cropped; (gx, gy) = its feet
        a = np.asarray(im)
        on = a[..., 3] >= 128
        ys, xs = np.where(on.any(1))[0], np.where(on.any(0))[0]
        y0, y1, x0, x1 = ys[0], ys[-1] + 1, xs[0], xs[-1] + 1
        a = a.astype(float)
        i = q(a[..., :3])
        i[~on] = KEY
        i = i[y0:y1, x0:x1]
        spritetab.append((x1 - x0, y1 - y0, int(gx - x0), int(gy - y0), len(data), n))
        data.extend(i.T.tobytes())
        return len(spritetab) - 1

    import brew_cast as bc
    mons = [[add_img(im, f'{kind}{v} {j}', bc.GX, bc.GY) for j, im in enumerate(bc.frames(kind, v))]
            for v in (0, 1) for kind in ('bean', 'mug', 'porta')]
    items = [add(n) for n in ITEMS[:2]] + [add_img(gold_cup(), 'gold cup', 15, 25)]
    gun = [add(n) for n in GUN]
    # always the clean face: gritted teeth when hit, asleep when beaten
    a, (l, t) = w.pic('STFST00')
    for x0, x1 in ((5, 10), (14, 19)):
        a[11:15, x0:x1, :3] = a[17, 7, :3]
        a[14, x0:x1, :3] = (60, 34, 20)
    nap = add_img(Image.fromarray(a), 'asleep', 0, 0)
    faces = [add(f'STF{k}') for k in ('ST00', 'ST01', 'ST02', 'KILL0', 'EVL0')] * 5 + [nap]
    digits = [add(f'STTNUM{i}') for i in range(10)] + [add('STTPRCNT')]

    walls, wix, wall_img = bytearray(), {}, []

    def addwall(name, rgb):
        if name not in wix:
            wix[name] = len(wix)
            i = q(rgb)
            walls.extend(i.T.tobytes())
            wall_img.append(P[i].astype(np.uint8))
        return wix[name]

    flats, fix = bytearray(), {}

    def addflat(n):
        if n not in fix:
            fix[n] = len(fix)
            flats.extend(q(w.flat(n)).tobytes())
        return fix[n]

    themes = []
    for ws, door, fl, ce in BREW_THEMES:
        ws = ws.split()
        ex = wall(ws[0]).copy()                   # the exit: a door and a lit sign in the theme's first wall
        ex[56:128, 32:96] = w.tex('DOOR3')[:72, :64]
        sign = np.asarray(Image.fromarray(w.tex('EXITSIGN')[:16, :32]).resize((64, 32), Image.NEAREST))
        ex[16:48, 32:96] = sign
        themes.append([addwall(n, wall(n)) for n in ws] + [addwall(door, wall(door)), addwall('EXIT_' + ws[0], ex),
                                                           addflat(fl), addflat(ce)])

    title = q(brew_title(w))
    names = (PUNS + PUNS)[:NNAMES]
    # status bar: Freedoom's, 32 -> 40 rows; its right half becomes one wide score panel
    bar = w.pic('STBAR')[0][..., :3].copy()
    arm = bar[:, 179:237].copy()
    mid = arm[:, 20:36]
    bar[:, 179:320] = np.concatenate([arm[:, :10]] + [mid] * 8 + [arm[:, -3:]], 1)[:, :141]
    bar[24:31, 106:142] = (66, 66, 66)
    bar[24:31, 186:316] = (66, 66, 66)
    barq = q(np.asarray(Image.fromarray(bar).resize((320, 40), Image.LANCZOS)))

    c = ['/* generated by tools/make_freedoom.py: do not edit.',
         ' * Art from Freedoom 0.13.0, Copyright (c) 2001-2024 Contributors to the',
         ' * Freedoom project, BSD licence: LICENSES/Freedoom.txt */',
         '#include "assets_fd.h"', '']

    def arr(name, b, typ='uint8_t'):
        c.append(f'const {typ} {name}[{len(b)}] = {{')
        for i in range(0, len(b), 32):
            c.append(','.join(str(v) for v in b[i:i + 32]) + ',')
        c.append('};')
    arr('fd_pal', [(r >> 3) << 11 | (g >> 2) << 5 | b >> 3 for r, g, b in P], 'uint16_t')
    arr('fd_pix', data)
    c.append(f'const fd_spr_t fd_spr[{len(spritetab)}] = {{')
    c += [f'  {{{a},{b},{l},{t},{o}}},   /* {n} */' for a, b, l, t, o, n in spritetab]
    c.append('};')
    c.append(f'const uint8_t fd_mon[{len(mons)}][10] = {{' + ','.join('{' + ','.join(map(str, m)) + '}' for m in mons) + '};')
    arr('fd_item', items); arr('fd_gun', gun); arr('fd_face', faces); arr('fd_digit', digits)
    arr('fd_walls', walls); arr('fd_flats', flats)
    c.append(f'const uint8_t fd_theme[{len(themes)}][7] = {{' + ','.join('{' + ','.join(map(str, t)) + '}' for t in themes) + '};')
    arr('fd_title', title.tobytes()); arr('fd_bar', barq.tobytes())
    c.append('const char *const fd_names[] = {' + ','.join(f'"{n}"' for n in names) + '};')
    open(os.path.join(ROOT, 'core', 'assets_fb.c'), 'w', newline='\n').write('\n'.join(c) + '\n')
    tot = len(data) + len(walls) + len(flats) + 64000 + 12800
    print(f'{len(spritetab)} sprites {len(data) // 1024} KB, {len(wix)} walls {len(walls) // 1024} KB, '
          f'{len(fix)} flats {len(flats) // 1024} KB, total {tot // 1024} KB')
    os.makedirs(os.path.join(ROOT, 'build'), exist_ok=True)
    sheet = Image.new('RGB', (128 * 10, 256 + 60))
    for i, im in enumerate(wall_img[:20]):
        sheet.paste(Image.fromarray(im), (i % 10 * 128, i // 10 * 128))
    sheet.paste(Image.fromarray(P[barq].astype(np.uint8)).resize((480, 60)), (0, 256))
    sheet.save(os.path.join(ROOT, 'build', 'freedoom_preview.png'))


if __name__ == '__main__':
    main()

# SPDX-License-Identifier: GPL-3.0-or-later
"""brew_cast.py - the coffee monsters for the Freedoom levels: burnt beans,
mugs and portafilters, in the manner of DARK ROAST's first bean (shaded
bodies, thin dark limbs, narrow glowing eyes under a scowl). Grumpy: neither
frightening nor cute. Drawn in code; frames(kind, variant, scale) gives the 10
pictures the game uses: 4 walking, 1 attacking, 5 falling apart."""
import math
import random

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

W, H, GX, GY = 96, 84, 48, 80             # canvas; the feet stand at (GX, GY)
LIMB = (44, 27, 17)
DARK = (22, 12, 7)
SS = 4


class Art:
    def __init__(self, scale):
        self.k = scale * SS
        self.size = (int(W * self.k), int(H * self.k))
        self.im = Image.new('RGBA', self.size, (0, 0, 0, 0))
        yy, xx = np.mgrid[0:self.size[1], 0:self.size[0]]
        self.x, self.y = xx / self.k, yy / self.k
        r = np.random.RandomState(7)
        n = Image.fromarray((r.rand(H, W) * 255).astype(np.uint8)).resize(self.size, Image.BICUBIC)
        self.grain = np.asarray(n) / 255.0

    def s(self, pts):
        return [(x * self.k, y * self.k) for x, y in pts]

    def mask(self, fn):
        m = Image.new('L', self.size, 0)
        fn(ImageDraw.Draw(m))
        return m

    def fill(self, m, col, light=None, grain=0.0):
        """paint through mask m; light is an array of brightness factors"""
        a = np.zeros(self.size[::-1] + (4,), np.float32)
        l = np.ones(self.size[::-1]) if light is None else light
        l = l * (1 + grain * (self.grain - .5))
        for c in range(3):
            a[..., c] = np.clip(col[c] * l + np.clip(l - 1.25, 0, 1) * 130, 0, 255)
        a[..., 3] = np.asarray(m)
        self.im.alpha_composite(Image.fromarray(a.astype(np.uint8), 'RGBA'))

    def ell(self, x, y, rx, ry):
        return self.mask(lambda d: d.ellipse(self.s([(x - rx, y - ry), (x + rx, y + ry)]), fill=255))

    def poly(self, pts):
        return self.mask(lambda d: d.polygon(self.s(pts), fill=255))

    def line(self, pts, w):
        def f(d):
            q = self.s(pts)
            d.line(q, fill=255, width=max(1, int(w * self.k)), joint='curve')
            r = w * self.k / 2
            for x, y in q:
                d.ellipse([x - r, y - r, x + r, y + r], fill=255)
        return self.mask(f)

    def ball(self, x, y, r, hi=1.3, lo=.42):          # lit from the upper left
        return np.clip(hi - np.hypot(self.x - x, self.y - y) / r, lo, hi)

    def tube(self, x, half, metal):                    # an upright round body
        t = np.clip((self.x - x) / half, -1, 1)
        if metal:                                      # brushed steel: a bright band, a dark core, a rim light
            return .62 + .85 * np.exp(-((t + .45) / .17) ** 2) + .32 * np.exp(-((t - .82) / .13) ** 2) - .25 * np.exp(-((t - .3) / .3) ** 2)
        return 1.12 - .16 * (t + .45) ** 2 - .42 * np.clip(t, 0, 1) ** 1.5

    def out(self):
        return self.im.resize((self.size[0] // SS, self.size[1] // SS), Image.LANCZOS)


def limbs(p, step, hip, y, reach, up, col=LIMB):
    """bent sticks, darker than the body, planted wide"""
    lit = p.ball(GX - 14, 30, 62, 1.35, .6)
    for s in (-1, 1):
        lift = max(0, s * step) * 4
        x, fx = GX + s * 8, GX + s * 11 + step * 3
        p.fill(p.line([(x, hip), (x + s * 3.5, (hip + GY) / 2 - lift), (fx, GY - 2.5 - lift)], 3.6), col, lit)
        p.fill(p.ell(fx + s * 1.5, GY - 2.4 - lift, 5, 2.4), col, lit * .8)
        ax = GX + s * reach
        if up:
            pts = [(ax, y), (ax + s * 9, y - 3), (ax + s * 8, y - 14)]
        else:
            pts = [(ax, y), (ax + s * 7.5, y + 5), (ax + s * 5, y + 14 - s * step * 3)]
        p.fill(p.line(pts, 3.4), col, lit)
        hx, hy = pts[-1]
        d = -1 if up else 1
        for a in (-2.4, 0, 2.4):                       # three blunt claws
            p.fill(p.line([(hx, hy), (hx + a, hy + d * 3.6)], 1.7), col, lit)


def scowl(p, x, y, w, mood, glow=(255, 150, 30)):
    """narrow slanted eyes under heavy brows, and a turned-down mouth"""
    for s in (-1, 1):
        ex = x + s * w
        inn, outr = ex - s * 4.8, ex + s * 5
        op = {'calm': 0, 'yell': .8, 'hit': 1.3}[mood]
        eye = [(inn, y + 1.6 - op * .4), (outr, y - 1.9 - op), (outr - s * .6, y + 2 + op * .3), (inn + s * 1.2, y + 3.6 + op * .4)]
        halo = p.poly(eye).filter(ImageFilter.GaussianBlur(1.6 * p.k))
        p.fill(halo.point(lambda v: v * 2 // 5), (200, 70, 10))
        p.fill(p.poly(eye), (255, 236, 190) if mood == 'hit' else glow)
        if mood != 'hit':
            p.fill(p.ell(ex - s * .9, y + 1.5, 1.15, 1.5), (60, 14, 0))
        p.fill(p.line([(inn - s * .8, y + .4 - op * .3), (outr + s * .8, y - 3.6 - op)], 2.1), DARK)


def mouth(p, x, y, w, mood):
    if mood == 'yell':
        p.fill(p.poly([(x - w, y + 6), (x - w * .55, y - .5), (x + w * .55, y - .5), (x + w, y + 6), (x + w * .5, y + 7.5), (x - w * .5, y + 7.5)]), DARK)
        p.fill(p.ell(x, y + 4.6, w * .52, 2.1), (255, 170, 60))
        p.fill(p.ell(x, y + 4.8, w * .3, 1.2), (255, 235, 170))
    else:
        p.fill(p.line([(x + w * t, y + 3.6 * t * t) for t in (-1, -.66, -.33, 0, .33, .66, 1)], 1.7), DARK)


def cracks(p, pts):
    for a in pts:
        p.fill(p.line(a, .9), DARK)


def pose(i):
    return (0, 1, 0, -1)[i % 4], (0, -1.5, 0, -1.5)[i % 4]


def bean(scale, v, i, mood):
    p = Art(scale)
    step, bob = pose(i)
    cy = 43 + bob
    c = [(140, 68, 34), (88, 46, 32)][v]
    limbs(p, step, cy + 19, cy + 1, 19, mood == 'yell')
    body = p.ell(GX, cy, 22, 26)
    p.fill(body, c, p.ball(GX - 9, cy - 14, 38), .3)
    # the crease: a dark groove with one lit lip, running over the face
    g = [(GX + 7 * math.sin(t * 3.0 - 1.5) * .8, cy - 25.5 + 51 * t) for t in [j / 16 for j in range(17)]]
    for a, b in ((0, 7), (12, 17)):
        p.fill(p.line(g[a:b], 2.8), DARK)
        p.fill(p.line([(x + 1.9, y) for x, y in g[a:b]], .8), c, np.full(p.x.shape, 1.55))
    if v:                                               # over-roasted: embers in the cracks
        for q in ([(GX - 18, cy + 9), (GX - 13, cy + 12), (GX - 11, cy + 18)], [(GX + 13, cy + 11), (GX + 9, cy + 16), (GX + 11, cy + 20)],
                  [(GX - 13, cy - 19), (GX - 9, cy - 16), (GX - 10, cy - 12)]):
            p.fill(p.line(q, 2.4), DARK)
            p.fill(p.line(q, 1), (255, 120, 20))
    scowl(p, GX, cy - 5, 9, mood)
    mouth(p, GX, cy + 7, 8, mood)
    return p.out()


def mug(scale, v, i, mood):
    p = Art(scale)
    step, bob = pose(i)
    top, bot = 24 + bob, 66 + bob
    c = [(206, 198, 184), (58, 108, 46)][v]             # stained stoneware; chipped green enamel
    limbs(p, step, bot - 2, top + 21, 20, mood == 'yell')
    ring = ImageChops.subtract(p.ell(GX + 21, top + 21, 12, 13.5), p.ell(GX + 21, top + 21, 7, 8.5))
    p.fill(ring, c, p.ball(GX + 14, top + 10, 34, 1.1, .4), .1)
    body = ImageChops.lighter(p.poly([(GX - 21, top), (GX + 21, top), (GX + 18.5, bot - 3), (GX - 18.5, bot - 3)]), p.ell(GX, bot - 3, 18.5, 4))
    p.fill(body, c, p.tube(GX, 21, False) * (1.06 - (p.y - top) / 210), .12)
    p.fill(p.ell(GX, top, 21, 5.2), c, p.tube(GX, 21, False) * 1.12)
    p.fill(p.ell(GX, top + .5, 18.4, 3.9), c, np.full(p.x.shape, .4))
    p.fill(p.ell(GX, top + 1.3, 17.2, 3), (74, 40, 20), 1.35 - (p.x - GX + 18) / 45)
    for x, l in ((-14, 11), (-11.8, 5), (12.5, 8)):      # coffee has run down the side
        p.fill(p.line([(GX + x, top + 4), (GX + x + .3, top + 4 + l)], 1.9), (92, 54, 28), p.tube(GX, 21, False))
    if v:
        for x, y, r in ((-15, bot - 12, 2.6), (14, bot - 20, 2), (9, bot - 5, 2.4)):
            p.fill(p.ell(GX + x, y, r, r * .8), (30, 28, 30))
    p.fill(p.poly([(GX + 5, top + 3.2), (GX + 12, top + 2.6), (GX + 9, top + 8)]), DARK)   # chipped rim
    cracks(p, [[(GX + 9, top + 8), (GX + 11, top + 11), (GX + 8.6, top + 13)], [(GX - 17, bot - 9), (GX - 12, bot - 12), (GX - 10, bot - 8)]])
    scowl(p, GX - 1, top + 18, 8.6, mood, (255, 140, 24))
    mouth(p, GX - 1, top + 29, 7.5, mood)
    return p.out()


def portafilter(scale, v, i, mood):
    p = Art(scale)
    step, bob = pose(i)
    top = 27 + bob
    c = [(150, 156, 166), (176, 126, 56)][v]            # steel; old brass
    grip = [(40, 38, 42), (88, 50, 28)][v]
    limbs(p, step, top + 34, top + 14, 19, mood == 'yell', (52, 46, 44))
    metal = p.tube(GX, 22, True)
    lift = -9 if mood == 'yell' else (0, -2, 0, 2)[i % 4]      # the handle, held out like a club
    a, b, e = (GX + 19, top + 9), (GX + 27, top + 8 + lift * .3), (GX + 43, top + 5 + lift)
    p.fill(p.line([a, b], 4.6), c, .55 + .9 * np.exp(-((p.y - top - 7) / 1.4) ** 2))
    d = 1.5 * np.exp(-((p.y - (top + 6 + lift * .65) + (p.x - GX - 35) * .2) / 1.5) ** 2)
    p.fill(p.line([b, e], 8), grip, .75 + d)
    p.fill(p.line([(b[0] - .5, b[1] - 3), (b[0] - .5, b[1] + 3)], 1.8), c, .7 + d * .5)
    for s in (-1, 1):                                    # twin spout
        p.fill(p.line([(GX + s * 3, top + 32), (GX + s * 6, top + 38), (GX + s * 6, top + 42)], 4), c, metal * .85)
        p.fill(p.ell(GX + s * 6, top + 43.6, 1.7, .9), DARK)
    basket = ImageChops.lighter(p.poly([(GX - 21, top), (GX + 21, top), (GX + 19, top + 20), (GX + 12, top + 33), (GX - 12, top + 33), (GX - 19, top + 20)]),
                                p.ell(GX, top + 32, 12, 3.4))
    p.fill(basket, c, metal * (1.08 - (p.y - top) / 130), .06)
    p.fill(ImageChops.multiply(basket, p.line([(GX - 22, top + 6), (GX + 22, top + 6)], 1)), DARK)
    for s in (-1, 1):                                    # locking lugs
        p.fill(p.poly([(GX + s * 19, top - 1.5), (GX + s * 26, top - 1), (GX + s * 26, top + 3.6), (GX + s * 20, top + 4.4)]), c, np.full(p.x.shape, .72 if s > 0 else 1.05))
    p.fill(p.ell(GX, top - 2.6, 16, 5.4), (70, 40, 22), p.ball(GX - 6, top - 6, 24, 1.4, .5), .9)   # the spent puck, heaped up
    p.fill(ImageChops.subtract(p.ell(GX, top, 22, 4.8), p.poly([(GX - 17, top - 9), (GX + 17, top - 9), (GX + 17, top + .6), (GX - 17, top + .6)])), c, metal * 1.15)
    scowl(p, GX, top + 14, 8.8, mood, (255, 140, 24))
    mouth(p, GX, top + 24, 7, mood)
    return p.out()


CAST = {'bean': bean, 'mug': mug, 'porta': portafilter}


def grounds(im, scale, seed, n, cx, cy, rx, ry, cols):
    r = random.Random(seed)
    d = ImageDraw.Draw(im)
    for _ in range(n):
        x, y = cx + r.gauss(0, rx / 2), min(GY - .5, cy + r.gauss(0, ry / 2))
        s = r.uniform(.5, 1.5)
        d.ellipse([(x - s) * scale, (y - s) * scale, (x + s) * scale, (y + s * .8) * scale], fill=r.choice(cols) + (255,))
    return im


def shatter(src, scale, seed, spread, fall, turn):
    """break the picture into chunks that fly apart and drop"""
    r = random.Random(seed)
    a = np.asarray(src)
    yy, xx = np.mgrid[0:a.shape[0], 0:a.shape[1]] / scale
    pts = [(GX + r.uniform(-22, 22), 44 + r.uniform(-24, 28)) for _ in range(11)]
    cell = np.argmin([np.hypot(xx - x, yy - y) for x, y in pts], 0)
    out = Image.new('RGBA', src.size, (0, 0, 0, 0))
    for j, (x, y) in enumerate(pts):
        b = a.copy()
        b[cell != j, 3] = 0
        piece = Image.fromarray(b).rotate(r.uniform(-turn, turn), Image.BICUBIC, center=(x * scale, y * scale))
        dy = min((y - 44) * spread * .6 + fall, GY - 5 - y)
        layer = Image.new('RGBA', src.size, (0, 0, 0, 0))
        layer.paste(piece, (int((x - GX) * spread * scale), int(dy * scale)))
        out.alpha_composite(layer)
    return out


COFFEE = [(58, 34, 18), (92, 56, 30), (36, 20, 12), (122, 80, 46)]


def remains(kind, scale, v):
    p = Art(scale)
    if kind == 'bean':                                   # a split husk on a heap of grounds
        c = [(140, 68, 34), (88, 46, 32)][v]
        p.fill(p.poly([(GX - 24, GY), (GX - 13, GY - 6), (GX, GY - 9), (GX + 13, GY - 6), (GX + 24, GY)]), (62, 36, 20), None, 1.0)
        for s in (-1, 1):
            p.fill(p.ell(GX + s * 9, GY - 8, 8.5, 5.4), c, p.ball(GX + s * 9 - 4, GY - 13, 14), .3)
            p.fill(p.ell(GX + s * 9, GY - 9, 6, 2.6), DARK)
        im = p.out()
        return grounds(im, scale, 3, 90, GX, GY - 3, 30, 5, COFFEE)
    if kind == 'mug':                                    # the bottom half, and shards in a puddle
        c = [(206, 198, 184), (58, 108, 46)][v]
        p.fill(p.ell(GX, GY - 3, 32, 3.4), (60, 32, 16), 1.5 - (p.x - GX + 32) / 60)
        t = p.tube(GX - 2, 18, False)
        p.fill(p.poly([(GX - 20, GY - 13), (GX - 13, GY - 9), (GX - 7, GY - 17), (GX, GY - 10), (GX + 7, GY - 14), (GX + 15, GY - 8), (GX + 14, GY - 3), (GX - 18, GY - 3)]), c, t, .12)
        for x, a, z in ((26, .4, 6), (-29, 2, 5), (20, 3, 4.4)):
            p.fill(p.poly([(GX + x + math.cos(a + q) * z, GY - 4 + math.sin(a + q) * z * .6) for q in (0, 2.2, 4)]), c, None, .2)
        return p.out()
    c, grip = [((150, 156, 166), (40, 38, 42)), ((176, 126, 56), (88, 50, 28))][v]   # on its side, puck knocked out
    m = .6 + .8 * np.exp(-((p.y - GY + 14) / 2.6) ** 2) - .2 * np.exp(-((p.y - GY + 5) / 3) ** 2)
    p.fill(p.line([(GX + 12, GY - 8), (GX + 20, GY - 6)], 4.4), c, m)
    p.fill(p.line([(GX + 21, GY - 6), (GX + 38, GY - 4.5)], 7.4), grip, .8 + 1.2 * np.exp(-((p.y - GY + 7.5) / 1.3) ** 2))
    p.fill(p.poly([(GX - 12, GY - 19), (GX + 6, GY - 17), (GX + 15, GY - 12), (GX + 15, GY - 5), (GX + 6, GY - 1), (GX - 12, GY)]), c, m, .06)
    p.fill(p.ell(GX - 12, GY - 9.5, 4, 9.6), c, np.full(p.x.shape, 1.1))
    p.fill(p.ell(GX - 12, GY - 9.5, 2.9, 8), (30, 20, 16))
    p.fill(p.ell(GX - 28, GY - 3.6, 9.5, 3.6), (62, 36, 20), p.ball(GX - 32, GY - 7, 18, 1.4, .5), .9)
    return grounds(p.out(), scale, 5, 45, GX - 20, GY - 1.5, 22, 3, COFFEE)


def frames(kind, v, scale=1.0):
    f = CAST[kind]
    hit = f(scale, v, 0, 'hit')
    back = hit.rotate(-7, Image.BICUBIC, center=(GX * scale, GY * scale))
    f1 = grounds(shatter(back, scale, 4, .10, 0, 5), scale, 1, 26, GX, 42, 34, 34, COFFEE)
    f2 = grounds(shatter(hit, scale, 4, .34, 8, 28), scale, 2, 60, GX, 50, 50, 40, COFFEE)
    f3 = grounds(shatter(hit, scale, 4, .52, 26, 70), scale, 6, 90, GX, 66, 56, 20, COFFEE)
    return [f(scale, v, i, 'calm') for i in range(4)] + [f(scale, v, 0, 'yell'), back, f1, f2, f3, remains(kind, scale, v)]


if __name__ == '__main__':                              # contact sheet
    import sys
    rows = [(k, v) for v in (0, 1) for k in CAST]
    s = Image.new('RGB', (10 * 130, len(rows) * 114), (96, 100, 92))
    for y, (k, v) in enumerate(rows):
        for x, im in enumerate(frames(k, v, 1.35)):
            s.paste(im, (x * 130, y * 114), im)
    s.save(sys.argv[1])

#!/usr/bin/env python3
"""gen_levels.py - makes candidate DARK ROAST levels: rooms cut by a random
binary split, doors or gaps between them, some loops, a second wall kind, then
start, exit, enemies and pickups placed by walking distance.

    python gen_levels.py <seed> <objects>       # prints one level's 16 rows"""
import random
import sys
from collections import deque


def bfs(g, s):
    d, q = {s: 0}, deque([s])
    while q:
        x, y = q.popleft()
        for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            n = (x + a, y + b)
            if n not in d and g[n[1]][n[0]] in '.D':
                d[n] = d[(x, y)] + 1
                q.append(n)
    return d


def sight(g, a, b):
    n = 64
    return all(g[int(a[1] + .5 + (b[1] - a[1]) * i / n)][int(a[0] + .5 + (b[0] - a[0]) * i / n)] == '.' for i in range(n + 1))


def level(seed, nobj, walls='#B'):
    r = random.Random(seed)
    A, B = walls
    g = [[A] * 16 for _ in range(16)]
    for y in range(1, 15):
        for x in range(1, 15):
            g[y][x] = '.'
    cuts = []

    def split(x0, y0, x1, y1, depth):           # inclusive room
        w, h = x1 - x0 + 1, y1 - y0 + 1
        if depth == 0 or (w < 7 and h < 7) or (depth < 3 and r.random() < .12):
            return
        vert = w > h if w != h else r.random() < .5
        kind = B if r.random() < .4 else A
        if vert:
            c = r.randint(x0 + 2, x1 - 2)
            for y in range(y0, y1 + 1):
                g[y][c] = kind
            cuts.append([(c, y) for y in range(y0, y1 + 1)])
            split(x0, y0, c - 1, y1, depth - 1); split(c + 1, y0, x1, y1, depth - 1)
        else:
            c = r.randint(y0 + 2, y1 - 2)
            for x in range(x0, x1 + 1):
                g[c][x] = kind
            cuts.append([(x, c) for x in range(x0, x1 + 1)])
            split(x0, y0, x1, c - 1, depth - 1); split(x0, c + 1, x1, y1, depth - 1)
    split(1, 1, 14, 14, 4)

    def openable(x, y):
        return (g[y][x - 1] == '.' == g[y][x + 1] and g[y - 1][x] not in '.D' and g[y + 1][x] not in '.D') or \
               (g[y - 1][x] == '.' == g[y + 1][x] and g[y][x - 1] not in '.D' and g[y][x + 1] not in '.D')
    for c in cuts:
        ok = [p for p in c if openable(*p)]
        if not ok:
            return None
        p = r.choice(ok)
        g[p[1]][p[0]] = 'D' if r.random() < .75 else '.'
    for _ in range(r.randint(1, 3)):            # loops
        ok = [p for c in cuts for p in c if g[p[1]][p[0]] in walls and openable(*p)]
        if ok:
            p = r.choice(ok)
            g[p[1]][p[0]] = r.choice('D.')
    for _ in range(r.randint(1, 4)):            # pillars in open floor
        x, y = r.randint(3, 12), r.randint(3, 12)
        if all(g[y + b][x + a] == '.' for a in (-1, 0, 1) for b in (-1, 0, 1)):
            g[y][x] = r.choice(walls)
    floor = [(x, y) for y in range(1, 15) for x in range(1, 15) if g[y][x] == '.']
    s = r.choice([p for p in floor if p[0] in (1, 14) or p[1] in (1, 14)])
    d = bfs(g, s)
    if any(p not in d for p in floor) or len(floor) < 95:
        return None
    ends = [(d[(x, y)], (x, y), e) for x, y in floor for e in ((0, y) if x == 1 else None, (15, y) if x == 14 else None,
                                                              (x, 0) if y == 1 else None, (x, 15) if y == 14 else None) if e]
    far, near, e = max(ends)
    if far < 20:
        return None
    ne, n = 8, nobj
    cand = [p for p in floor if d[p] >= 5 and p != near and not (d[p] < 8 and sight(g, s, p))]
    r.shuffle(cand)
    put, objs = [], []
    for p in cand:                              # spread out
        if len(put) < n and all(abs(p[0] - q[0]) + abs(p[1] - q[1]) >= 3 for q in put):
            put.append(p)
    if len(put) < n:
        return None
    kinds = ['e'] * ne + (['h', 'a', 'a', 'h', 's', 's', 's'])[:n - ne]
    face = {}
    for ch, (a, b) in {'>': (1, 0), '<': (-1, 0), 'v': (0, 1), '^': (0, -1)}.items():
        k = 0
        while g[s[1] + b * (k + 1)][s[0] + a * (k + 1)] == '.':
            k += 1
        face[ch] = k
    for p, k in zip(put, kinds):
        g[p[1]][p[0]] = k
    g[s[1]][s[0]] = max(face, key=face.get)
    g[e[1]][e[0]] = 'X'
    return [''.join(q) for q in g], far, sum(q.count('D') for q in g)


if __name__ == '__main__':
    res = level(int(sys.argv[1]), int(sys.argv[2]))
    print('\n'.join(res[0]) if res else 'rejected')

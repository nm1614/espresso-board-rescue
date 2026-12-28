#!/usr/bin/env python3
"""make_levels.py - packs levels.txt into build/levels.h for game.c and checks
every level: closed border, one player start, limits on enemies and items,
everything reachable (doors count as passable), the exit reachable.

Also writes build/levels.json, which ../screen and the tests use for the level names."""
import json
import os
import sys
from collections import deque

HERE = os.path.dirname(os.path.abspath(__file__))
TILES = {'.': 0, '#': 1, 'B': 2, 'M': 3, 'D': 4, 'X': 5}
OBJS = {'e': 0, 'h': 1, 'a': 2, 's': 3}
FACE = {'>': 0, 'v': 64, '<': 128, '^': 192}
MAX_E, MAX_I = 8, 8


def parse(path):
    levels, cur = [], None
    for raw in open(path, encoding='utf-8'):
        line = raw.rstrip('\n')
        if line.startswith('#') and cur is None or not line.strip():
            continue
        if line.startswith('level '):
            _, num, name = line.split(' ', 2)
            cur = {'name': name, 'rows': []}
            levels.append(cur)
            continue
        if cur is not None and len(cur['rows']) < 16:
            cur['rows'].append(line)
            if len(cur['rows']) == 16:
                cur = None
    return levels


def check(lv, n):
    rows = lv['rows']
    err = lambda m: sys.exit(f'level {n} ({lv["name"]}): {m}')
    if len(rows) != 16 or any(len(r) != 16 for r in rows):
        err('must be 16 rows of 16 characters')
    tiles, objs, start = [], [], None
    for y, r in enumerate(rows):
        for x, ch in enumerate(r):
            if ch in TILES:
                tiles.append(TILES[ch])
            elif ch in OBJS:
                tiles.append(0)
                objs.append((y * 16 + x, OBJS[ch]))
            elif ch in FACE:
                tiles.append(0)
                if start:
                    err('more than one player start')
                start = (y * 16 + x, FACE[ch])
            else:
                err(f'unknown tile {ch!r} at {x},{y}')
            if (x in (0, 15) or y in (0, 15)) and tiles[-1] in (0, 4):
                err(f'border open at {x},{y}')
    if not start:
        err('no player start')
    ne = sum(1 for _, t in objs if t == 0)
    ni = len(objs) - ne
    if ne > MAX_E or ni > MAX_I:
        err(f'{ne} enemies / {ni} items (max {MAX_E} / {MAX_I})')
    # reachability from the start, doors passable
    seen, q = {start[0]}, deque([start[0]])
    while q:
        i = q.popleft()
        for d in (1, -1, 16, -16):
            j = i + d
            if 0 <= j < 256 and j not in seen and tiles[j] in (0, 4):
                seen.add(j)
                q.append(j)
    for i, t in objs:
        if i not in seen:
            err(f'object at {i % 16},{i // 16} unreachable')
    exits = [i for i, t in enumerate(tiles) if t == 5]
    if not any(e + d in seen for e in exits for d in (1, -1, 16, -16) if 0 <= e + d < 256):
        err('exit unreachable')
    # enemies first, then items: game.c indexes them in this order
    objs.sort(key=lambda o: (o[1] != 0,))
    return tiles, objs, start


def pack(tiles, objs, start, n):
    """one level as game.c's level_start() reads it"""
    err = lambda m: sys.exit(f'level {n}: {m}')
    border = {tiles[i] for i in range(256) if i % 16 in (0, 15) or i // 16 in (0, 15)} - {5}
    exits = [i for i, t in enumerate(tiles) if t == 5]
    if len(border) != 1 or len(exits) != 1:
        err('needs one kind of border wall and exactly one exit')
    if exits[0] % 16 not in (0, 15) and exits[0] // 16 not in (0, 15):
        err('the exit must be in the border')
    a = border.pop()
    other = sorted({t for t in tiles if t in (1, 2, 3)} - {a})
    if len(other) > 1:
        err('at most two kinds of wall')
    b = other[0] if other else a
    inner = [tiles[y * 16 + x] for y in range(1, 15) for x in range(1, 15)]
    code = [0 if t == 0 else 3 if t == 4 else 1 if t == a else 2 for t in inner]
    cnt = [sum(1 for _, k in objs if k == j) for j in range(4)]
    objs = sorted(objs, key=lambda o: o[1])
    return bytes([b << 4 | a, start[0], exits[0], start[1] | cnt[0], cnt[1] << 4 | cnt[2], cnt[3]] +
                 [code[i] << 6 | code[i + 1] << 4 | code[i + 2] << 2 | code[i + 3] for i in range(0, 196, 4)] +
                 [o[0] for o in objs])


MAPS = 4                                        # game.c: level n uses map n & 3, turned 180 degrees if n & 4


def main():
    levels = parse(os.path.join(HERE, 'levels.txt'))
    if len(sys.argv) > 1:                       # the first N levels only
        levels = levels[:int(sys.argv[1])]
    if len(levels) > 2 * MAPS:
        sys.exit(f'at most {2 * MAPS} levels')
    for n in range(MAPS, len(levels)):          # keep the name, use the turned map
        turn = {'>': '<', '<': '>', '^': 'v', 'v': '^'}
        levels[n]['rows'] = [''.join(turn.get(c, c) for c in reversed(r)) for r in reversed(levels[n - MAPS]['rows'])]
    checked = [check(lv, n) for n, lv in enumerate(levels, 1)]
    recs = [pack(*c, n) for n, c in enumerate(checked[:MAPS], 1)]
    out = ['/* generated by make_levels.py from levels.txt: do not edit */',
           f'#define NLEVELS {len(levels)}', '']
    for i, r in enumerate(recs):
        out.append(f'static const uint8_t lv_{i}[{len(r)}] = {{' + ','.join(map(str, r)) + '};')
    out.append(f'static const uint8_t *const lv_ptr[{MAPS}] = {{' + ', '.join(f'lv_{i}' for i in range(len(recs))) + '};')
    os.makedirs(os.path.join(HERE, 'build'), exist_ok=True)
    with open(os.path.join(HERE, 'build', 'levels.h'), 'w', newline='\n') as f:
        f.write('\n'.join(out) + '\n')
    with open(os.path.join(HERE, 'build', 'levels.json'), 'w', newline='\n') as f:
        json.dump([{'name': lv['name'], 'rows': lv['rows']} for lv in levels], f, indent=1)
    print(f'levels: {len(levels)} checked, {len(recs)} maps, {sum(map(len, recs))} bytes')


if __name__ == '__main__':
    main()

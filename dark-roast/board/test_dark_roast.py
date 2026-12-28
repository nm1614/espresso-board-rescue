#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""
test_dark_roast.py - plays DARK ROAST in the HC08 emulator.

A bot plays the whole game through the panel keypad, seeing only what the
display sees: it rebuilds the world from the messages (World below is the
reference model for ../screen), finds its way to the exit through doors, turns
to face enemies and shoots them. Checks:
  start     H2 and B7 at 9600 baud, then 76,800 baud, then the title
  safety    heater off and output latches $00 all game, no watchdog resets
  keypad    all 30 keys arrive as themselves
  world     the map from W messages equals levels.txt; doors open on contact
  play      walls stop the player, shots kill enemies, enemies shoot back,
            pickups count, every level is finished, victory (M6)
  resync    the world is sent again every 2 s
  quit      holding turn-left + turn-right for 3 s restarts the board

    python dark-roast/board/build.py
    python dark-roast/board/test_dark_roast.py   # one process per level
"""
import json
import math
import multiprocessing
import os
import re
import sys
from collections import deque

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'tools'))

from hc08emu import Board2           # noqa: E402
from hc08emu.ansi import Screen      # noqa: E402

BUILD = os.path.join(HERE, 'build')
IMG = os.path.join(BUILD, 'dark_roast.bin')
FAILS = []


def check(cond, msg):
    print(('  ok   ' if cond else '  FAIL ') + msg)
    if not cond:
        FAILS.append(msg)


def sym(name):
    """address of a static variable, from the linked listing"""
    with open(os.path.join(BUILD, 'game.rst')) as f:
        for line in f:
            m = re.match(r'\s+(?:0000)?([0-9A-F]{4})\s+\d+\s+' + re.escape(name) + r'(?::\s*$|\s*=)', line)
            if m:
                return int(m.group(1), 16)
    raise KeyError(name)


def key(name):
    """'keypad/button' -> emulator key number"""
    p, n = name.split('/')
    return (int(p) - 1) * 5 + int(n) - 1


# the machine, left to right: 2/5 2/4 2/3 2/2 2/1 [screen] 6/1 6/2 6/3
TL, FW, TR, BK, FIRE = (key(k) for k in ('2/1', '2/2', '6/1', '6/2', '6/3'))
SIDE_L, SIDE_R, FREE = key('2/5'), key('2/4'), key('2/3')
CODES = {'.': 0, '#': 1, 'B': 2, 'M': 3, 'D': 4, 'X': 5}


def boot(secs=3.0):
    """power on and wait for the title (the game gives the display 2.5 s to start)"""
    b = Board2(open(IMG, 'rb').read(), verbose=False)
    b.power_on()
    b.mcu.run(seconds=secs)
    return b


def outputs_always_off(b):
    return not b.pin_out('H', 1) and all(lvl != 1 for _, lvl in b.heater_history) and \
        all(not (k == 'latch' and m.startswith(('OUT0', 'OUT1')) and not m.endswith('-> 00000000'))
            for _, k, m in b.events)


class World:
    """What the screen board keeps for DARK ROAST."""

    def __init__(self):
        self.mode = None
        self.level = None
        self.map = [[None] * 16 for _ in range(16)]
        self.player = None
        self.enemies = {}
        self.items = {}
        self.hud = None
        self.events = ''
        self.w_count = 0
        self.baud_switch = False
        self.states_seen = set()

    def msg(self, m):
        k, a = m[0], m[1:]
        if k == 'B':
            self.baud_switch = True
        elif k == 'M':
            self.mode = int(a)
        elif k == 'L':
            self.level = ord(a) - 48             # '0' + n: past 9 come : ; < ...
            self.map = [[None] * 16 for _ in range(16)]
            self.enemies, self.items = {}, {}
        elif k == 'W':
            r = int(a[0], 16)
            self.map[r] = [int(c, 16) for c in a[1:17]]
            self.w_count += 1
        elif k == 'V':
            self.player = (int(a[0:4], 16) / 256, int(a[4:8], 16) / 256, int(a[8:10], 16))
        elif k == 'E':
            self.enemies[int(a[0])] = (int(a[1:3], 16) / 16, int(a[3:5], 16) / 16, int(a[5]))
            self.states_seen.add(int(a[5]))
        elif k == 'T':
            t = int(a[1:3], 16)
            self.items[int(a[0], 16)] = (t % 16, t // 16, int(a[3]), a[4] == '1')
        elif k == 'U':
            self.hud = tuple(int(v) for v in a.split(','))
        elif k == 'X':
            self.events += a

    def solid(self, x, y):
        t = self.map[int(y)][int(x)]
        return t is None or (t != 0 and t != 6)

    def los(self, x0, y0, x1, y1):
        n = int(max(abs(x1 - x0), abs(y1 - y0)) * 32) + 1
        return all(not self.solid(x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n) for i in range(1, n))


class Bot:
    def __init__(self, b):
        self.b, self.m = b, b.mcu
        self.world = World()
        self.fed = 0
        self.scr = Screen()
        self.held = set()
        self.stats = {'shots': 0, 'deaths': 0, 'blocked': 0}
        self.ignore = {}            # enemy -> time until which shooting it is pointless
        self.tries = {}             # enemy -> (shots at it, its state then)
        self.last_pos, self.still = None, 0

    def update(self):
        out = self.b.sci_out
        if self.fed < len(out):
            self.scr.feed(bytes(x[1] for x in out[self.fed:]))
            self.fed = len(out)
            while self.scr.apc:
                self.world.msg(self.scr.apc.pop(0))

    def hold(self, keys):
        for k in set(self.held) - set(keys):
            self.b.press_key(k, False)
        for k in set(keys) - set(self.held):
            self.b.press_key(k, True)
        self.held = set(keys)

    def run(self, s):
        self.m.run(seconds=s)
        self.update()

    def path_to(self, sx, sy, goals):
        """BFS to the nearest goal tile; returns the tiles to walk, ending at the goal."""
        w = self.world
        start = (int(sx), int(sy))
        prev, q = {start: None}, deque([start])
        while q:
            c = q.popleft()
            if c in goals and c != start:
                path = [c]
                while prev[path[-1]] != start:
                    path.append(prev[path[-1]])
                return list(reversed(path))
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                n = (c[0] + dx, c[1] + dy)
                if 0 <= n[0] < 16 and 0 <= n[1] < 16 and n not in prev and w.map[n[1]][n[0]] in (0, 4, 6):
                    prev[n] = c
                    q.append(n)
        return None

    def path_to_exit(self, sx, sy):
        w = self.world
        start = (int(sx), int(sy))
        prev, q = {start: None}, deque([start])
        goal = None
        while q:
            c = q.popleft()
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                n = (c[0] + dx, c[1] + dy)
                if not (0 <= n[0] < 16 and 0 <= n[1] < 16) or n in prev:
                    continue
                t = w.map[n[1]][n[0]]
                if t == 5:
                    goal = c
                    exit_tile = n
                    q.clear()
                    break
                if t in (0, 4, 6):
                    prev[n] = c
                    q.append(n)
        if goal is None:
            return None
        path = [exit_tile, goal]
        while prev[path[-1]] is not None:
            path.append(prev[path[-1]])
        return list(reversed(path))[1:]          # next tiles, ending at the exit

    def step(self):
        """One decision (every 40 ms of emulated time)."""
        w = self.world
        if w.player is None or w.mode != 1:
            return []
        px, py, pa = w.player
        now = self.m.time()
        hp, ammo = (w.hud or (100, 0))[:2]
        # stuck against something: back off and turn
        if self.last_pos and math.hypot(px - self.last_pos[0], py - self.last_pos[1]) < 0.01:
            self.still += 1
        else:
            self.still = 0
        self.last_pos = (px, py)
        if self.still > 40:
            self.still = 0
            self.stats['blocked'] += 1
            return [BK, TR]
        # enemy in sight (and ammo): turn to it and shoot
        best = None
        for i, (ex, ey, st) in w.enemies.items():
            if st == 4 or not ammo or self.ignore.get(i, 0) > now:
                continue
            d = math.hypot(ex - px, ey - py)
            if d < 8 and w.los(px, py, ex, ey) and (best is None or d < best[0]):
                best = (d, ex, ey, i, st)
        if best:
            want = math.atan2(best[2] - py, best[1] - px) * 128 / math.pi % 256
            diff = (want - pa + 128) % 256 - 128
            if abs(diff) <= 3:
                n, st0 = self.tries.get(best[3], (0, best[4]))
                if best[4] != st0 and best[4] == 3:
                    n = 0                                # it was hit
                self.tries[best[3]] = (n + 1, best[4])
                if n >= 6:                               # shots are not landing: leave it
                    self.ignore[best[3]] = now + 4
                    self.tries[best[3]] = (0, best[4])
                self.stats['shots'] += 1
                return [FIRE]
            return [TR] if diff > 0 else [TL]
        # low on something: fetch it first
        want_kinds = ([2] if ammo < 8 else []) + ([1] if hp < 50 else [])
        goals = {(x, y) for x, y, k, taken in w.items.values() if not taken and k in want_kinds}
        path = self.path_to(px, py, goals) if goals else None
        if not path:
            path = self.path_to_exit(px, py)
        if not path:
            return [FW]
        tx, ty = path[0]
        if len(path) > 1 and math.hypot(tx + .5 - px, ty + .5 - py) < 0.35:
            tx, ty = path[1]
        want = math.atan2(ty + .5 - py, tx + .5 - px) * 128 / math.pi % 256
        diff = (want - pa + 128) % 256 - 128
        if abs(diff) > 12:
            return [TR] if diff > 0 else [TL]
        return [FW] + ([TR] if diff > 3 else [TL] if diff < -3 else [])


def start_level(n):
    """Jump to level n the way the game does (level n - 1 done, fire)."""
    b = boot()
    bot = Bot(b)
    bot.update()

    def press():
        bot.hold([FIRE]); bot.run(0.1); bot.hold([]); bot.run(0.4)
    press()
    if n:
        b.mcu.mem[sym('_f_lv')] = n - 1
        b.mcu.mem[sym('_f_mode')] = 5
        bot.run(1.7)
        press()
    return b, bot, press


def play_level(n):
    """Start level n and finish it."""
    levels = json.load(open(os.path.join(BUILD, 'levels.json')))
    rows = levels[n]['rows']
    b, bot, press = start_level(n)
    w, mem, bad = bot.world, b.mcu.mem, []
    if w.level != n or w.mode != 1:
        bad.append(f'did not start (L{w.level} M{w.mode})')
    got = [[4 if t == 6 else t for t in row] for row in w.map]
    if got != [[CODES.get(c, 0) for c in row] for row in rows]:
        bad.append('map differs from levels.txt')
    objs = {c: {(x, y) for y in range(16) for x in range(16) if rows[y][x] == c} for c in 'ehas'}
    if len(w.enemies) != len(objs['e']):
        bad.append(f'{len(w.enemies)} enemies')
    for k, c in ((1, 'h'), (2, 'a'), (3, 's')):
        if {(x, y) for x, y, kind, _ in w.items.values() if kind == k} != objs[c]:
            bad.append(f'items {c} differ')
    t0, deaths = b.mcu.time(), 0
    while b.mcu.time() < t0 + 240 and w.mode not in (5, 6):
        if w.mode == 3:
            deaths += 1
            bot.hold([]); bot.run(1.7); press()
            continue
        bot.hold(bot.step())
        bot.run(0.04)
    if w.mode != (6 if n == len(levels) - 1 else 5):
        bad.append(f'not finished (M{w.mode})')
    if 3 in w.states_seen:
        bad.append('a "hurt" state was sent')
    if not outputs_always_off(b):
        bad.append('heater or outputs came on')
    if b.mcu.reset_count != 1:
        bad.append('watchdog reset')
    deep = next(a for a in range(0x400, 0x450) if mem[a])     # start-up cleared the stack area
    if deep < 0x410:
        bad.append('stack nearly full')
    return {'n': n, 'bad': bad, 'ev': w.events, 's': b.mcu.time() - t0, 'deaths': deaths, 'sp': deep}


def walk_level(n):
    """Start level n and walk it without shooting: enemies hit back, things get picked up."""
    b, bot, _ = start_level(n)
    w = bot.world
    t0 = b.mcu.time()
    bot.ignore = {i: 1e9 for i in range(8)}
    while b.mcu.time() < t0 + 40 and w.mode == 1:
        bot.hold([k for k in bot.step() if k != FIRE])
        bot.run(0.04)
    return w.events if b.mcu.reset_count == 1 else 'reset'


def main():
    levels = json.load(open(os.path.join(BUILD, 'levels.json')))

    print('start')
    b = boot()
    bot = Bot(b)
    bot.update()
    w = bot.world
    sc0 = Screen()
    sc0.feed(bytes(x[1] for x in b.sci_out[:20]))
    check(sc0.apc[:2] == ['H2', 'B7'], f'H2 and B7 first, at 9600 baud {sc0.apc[:2]}')
    check(abs(b.mcu.sci.baud() - 76800) < 1, f'then 76,800 baud ({b.mcu.sci.baud():.0f})')
    check(w.mode == 0, 'title (M0)')

    print('keypad')
    rows, seen = sym('_keyrow'), []
    for k in range(30):
        b.press_key(k); b.mcu.run(seconds=0.02)
        seen.append([b.mcu.mem[rows + r] for r in range(1, 7)] == [1 << k % 5 if r == k // 5 else 0 for r in range(6)])
        b.press_key(k, False); b.mcu.run(seconds=0.02)
    check(all(seen), 'each of the 30 keys shows up in its own row and bit')
    b = boot()                       # (some of those keys start the game)
    bot = Bot(b)
    bot.update()
    w = bot.world

    print('world')
    bot.hold([FIRE])
    bot.run(0.1)
    bot.hold([])
    bot.run(0.4)
    check(w.mode == 1 and w.level == 0, f'fire starts level 1 (M{w.mode} L{w.level})')
    want = [[CODES.get(c, 0) for c in row] for row in levels[0]['rows']]
    check(w.map == want, 'map from W messages = levels.txt level 1')
    check(len(w.enemies) == sum(r.count('e') for r in levels[0]['rows']), f'{len(w.enemies)} enemies announced')
    check(len(w.items) == sum(r.count(c) for r in levels[0]['rows'] for c in 'has'), f'{len(w.items)} items announced')
    check(w.hud == (100, 30, 0, 0), f'HUD {w.hud}')

    # walk straight into the wall ahead of the start (east along row 1)
    x0 = w.player[0]
    bot.hold([FW])
    bot.run(3.0)
    bot.hold([])
    bot.run(0.1)
    check(w.player[0] > x0 + 2 and w.player[0] < 6.8, f'walked east and stopped at the wall (x {x0:.2f} -> {w.player[0]:.2f})')
    n_w = w.w_count
    bot.run(2.2)
    check(w.w_count >= n_w + 16, 'whole map re-sent within 2 s')

    print('sidestep (2/5, 2/4) and the free button 2/3')
    for _ in range(300):                         # face south, so sidestepping moves along x
        if abs(w.player[2] - 64) < 4:
            break
        bot.hold([TR]); bot.run(0.03)
    bot.hold([]); bot.run(0.1)
    p = w.player
    seen = []
    for k in (SIDE_R, SIDE_L, FREE):
        bot.hold([k]); bot.run(0.4); bot.hold([]); bot.run(0.1)
        seen.append(w.player)
    check(seen[0][0] < p[0] - 0.5 and seen[0][2] == p[2], f'2/4 steps right without turning (x {p[0]:.2f} -> {seen[0][0]:.2f})')
    check(seen[1][0] > seen[0][0] + 0.5 and seen[1][2] == p[2], f'2/5 steps left without turning (x -> {seen[1][0]:.2f})')
    check(seen[2] == seen[1], '2/3 does nothing')

    print('play (bot), every level in its own process')
    with multiprocessing.Pool(min(len(levels), max(1, (os.cpu_count() or 2) - 4))) as pool:
        res = pool.map(play_level, range(len(levels)), chunksize=1)
        walks = pool.map(walk_level, range(len(levels)), chunksize=1)
    ev = ''.join(x['ev'] for x in res)
    for x in res:
        check(not x['bad'], f"level {x['n'] + 1:2d} {levels[x['n']]['name']}: {x['s']:.0f} s, {x['ev'].count('f')} shots, "
              f"{x['ev'].count('k')} kills, {x['deaths']} deaths, stack down to ${x['sp']:04X}" + ''.join('; ' + m for m in x['bad']))
    ev = ''.join(walks)
    check('o' in ev and 'h' in ev and 'p' in ev and 'reset' not in walks, 'without shooting: doors open, enemies shoot back, pickups count')

    print('quit')
    bot.hold([TL, TR])
    bot.run(3.4)
    check(w.mode == 4, 'M4 sent after 3 s of turn-left + turn-right')
    bot.hold([])
    n = len(b.sci_out)
    bot.run(4.0)
    check(b.mcu.reset_count == 2 and w.mode == 0 and len(b.sci_out) > n, 'then the board restarts and shows the title again')
    check(outputs_always_off(b), 'heater and outputs off from first to last')
    print('\nALL PASSED' if not FAILS else f'\n{len(FAILS)} FAILED')
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())

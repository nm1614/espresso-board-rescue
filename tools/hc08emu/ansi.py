# SPDX-License-Identifier: GPL-3.0-or-later
"""
ansi.py - a tiny ANSI/VT100 screen model, enough for what a game on the board
sends over RS-485: cursor positioning (ESC[r;cH), clear screen (ESC[2J),
save/restore cursor (ESC 7 / ESC 8), SGR and private modes (ignored),
printable ASCII. Application commands (ESC _ ... ESC \\, the screen-board
messages) are not shown; they are collected in .apc.
"""


class Screen:
    def __init__(self, rows=24, cols=80):
        self.rows, self.cols = rows, cols
        self.clear()
        self._esc = None
        self._apc = None            # inside ESC _ ... ESC \ (application command)
        self.apc = []               # every application command received

    def clear(self):
        self.buf = [[' '] * self.cols for _ in range(self.rows)]
        self.r = self.c = 0

    def feed(self, data):
        for b in data:
            ch = chr(b)
            if self._apc is not None:   # APC payload: terminals show nothing
                if self._apc.endswith('\x1b'):
                    if ch == '\\':
                        self.apc.append(self._apc[:-1])
                        self._apc = None
                        continue
                    self._apc = self._apc[:-1]
                self._apc += ch
                continue
            if self._esc == '' and ch == '_':
                self._esc = None
                self._apc = ''
                continue
            if self._esc is not None:
                self._esc += ch
                if self._esc == '[' or (len(self._esc) > 1 and not ch.isalpha()):
                    continue
                self._do_esc(self._esc)
                self._esc = None
            elif b == 27:
                self._esc = ''
            elif ch == '\r':
                self.c = 0
            elif ch == '\n':
                self.r = min(self.r + 1, self.rows - 1)
            elif 32 <= b < 127:
                if self.r < self.rows and self.c < self.cols:
                    self.buf[self.r][self.c] = ch
                self.c += 1

    def _do_esc(self, s):
        if s == '7':                    # DECSC save cursor
            self._saved = (self.r, self.c)
            return
        if s == '8':                    # DECRC restore cursor
            self.r, self.c = getattr(self, '_saved', (0, 0))
            return
        if not s.startswith('['):
            return
        body, cmd = s[1:-1], s[-1]
        if cmd in 'Hf':
            parts = (body.split(';') + ['', ''])[:2]
            self.r = max(0, min(self.rows - 1, int(parts[0] or 1) - 1))
            self.c = max(0, min(self.cols - 1, int(parts[1] or 1) - 1))
        elif cmd == 'J' and body == '2':
            buf_r, buf_c = self.r, self.c
            self.clear()
            self.r, self.c = buf_r, buf_c

    def text(self):
        return '\n'.join(''.join(row).rstrip() for row in self.buf).rstrip('\n')

    def line(self, r):
        return ''.join(self.buf[r]).rstrip()

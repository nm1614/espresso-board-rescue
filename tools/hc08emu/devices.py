# SPDX-License-Identifier: GPL-3.0-or-later
"""
devices.py - peripheral chips on the controller boards.

M48T86   : ST M48T86 / Dallas DS12887 (MC146818-compatible) RTC + 114 B NVRAM,
           Intel bus mode (AS, RD, WR, CS), as wired on board 2.
I2CEEPROM: 24Cxx serial EEPROM, bit-level I2C slave on open-drain lines.
"""
import random


def bcd(v):
    return ((v // 10) << 4) | (v % 10)


def unbcd(v):
    return (v >> 4) * 10 + (v & 0xF)


class M48T86:
    """Registers 0-13 are the clock, 14-127 are NVRAM.
    0 sec, 1 sec alarm, 2 min, 3 min alarm, 4 hour, 5 hour alarm,
    6 weekday (1-7), 7 date, 8 month, 9 year, 10 A (UIP DV2-0 RS3-0),
    11 B (SET PIE AIE UIE SQWE DM 24/12 DSE), 12 C (IRQF PF AF UF), 13 D (VRT).
    mode: 'ok'     battery good, keeps time across power-off
          'flat'   battery flat (VRT=0): contents are garbage at power-up and
                   the oscillator is off (what a worn-out chip shows)
          'absent' no chip: the bus floats, reads $FF
    """
    MONTH_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)

    def __init__(self, log, mode='ok'):
        self.log = log
        self.mode = mode
        self.reg = bytearray(128)
        self.reg[10] = 0x20          # oscillator on
        self.reg[11] = 0x02          # BCD, 24 h
        self.reg[13] = 0x80
        self.frac = 0.0
        self.last_t = 0.0
        self.addr = 0
        self.writes = 0

    # ------------------------------------------------------------ setup
    def set_time(self, hour, minute, second=0, weekday=1, date=1, month=1,
                 year=0):
        b = not (self.reg[11] & 0x04)
        f = bcd if b else (lambda v: v)
        self.reg[0], self.reg[2], self.reg[4] = f(second), f(minute), f(hour)
        self.reg[6], self.reg[7], self.reg[8], self.reg[9] = \
            f(weekday), f(date), f(month), f(year)

    def power_up(self, now, seed=None, garbage=None):
        """Called at board power-on. With a flat battery the clock registers
        and NVRAM come up as garbage, oscillator off, VRT=0."""
        self.last_t = now
        self.frac = 0.0
        if self.mode == 'flat':
            rnd = random.Random(seed)
            for i in range(128):
                self.reg[i] = rnd.randrange(256)
            self.reg[10] &= 0x0F       # DV = 000: oscillator off
            self.reg[13] = 0x00        # VRT = 0
            if garbage:
                for k, v in garbage.items():
                    self.reg[k] = v & 0xFF
            self.reg[12] = 0
        elif self.mode == 'ok':
            self.reg[13] = 0x80

    def running(self):
        return (self.reg[10] & 0x70) == 0x20 and not (self.reg[11] & 0x80)

    # ------------------------------------------------------------ time
    def advance(self, now):
        dt = now - self.last_t
        self.last_t = now
        if not self.running() or dt <= 0:
            return
        self.frac += dt
        n = int(self.frac)
        if n:
            self.frac -= n
            self.tick(n)

    def tick(self, n):
        is_bcd = not (self.reg[11] & 0x04)
        g = unbcd if is_bcd else (lambda v: v)
        f = bcd if is_bcd else (lambda v: v)
        r = self.reg
        s, m, h = g(r[0]), g(r[2]), g(r[4])
        wd, d, mo, y = g(r[6]), g(r[7]), g(r[8]), g(r[9])
        total = s + n
        s = total % 60
        carry = total // 60
        if carry:
            total = m + carry
            m = total % 60
            carry = total // 60
        if carry:
            total = h + carry
            h = total % 24
            days = total // 24
            for _ in range(days):
                wd = wd % 7 + 1 if 1 <= wd <= 7 else wd + 1 & 0xFF
                dim = self.MONTH_DAYS[(mo - 1) % 12] + (1 if mo == 2 and y % 4 == 0 else 0)
                d += 1
                if d > dim:
                    d = 1
                    mo += 1
                    if mo > 12:
                        mo = 1
                        y = (y + 1) % 100
        r[0], r[2], r[4] = f(s) & 0xFF, f(m) & 0xFF, f(h) & 0xFF
        r[6], r[7], r[8], r[9] = f(wd) & 0xFF, f(d) & 0xFF, f(mo) & 0xFF, f(y) & 0xFF

    def time_str(self):
        r = self.reg
        if self.mode == 'absent':
            return 'absent'
        if not (r[11] & 0x04):
            return (f'{r[4]:02X}:{r[2]:02X}:{r[0]:02X} wd={r[6]:02X} '
                    f'{r[7]:02X}/{r[8]:02X}/{r[9]:02X} (BCD) A=${r[10]:02X} '
                    f'B=${r[11]:02X} VRT={r[13] >> 7}')
        return (f'{r[4]}:{r[2]}:{r[0]} wd={r[6]} {r[7]}/{r[8]}/{r[9]} '
                f'A=${r[10]:02X} B=${r[11]:02X} VRT={r[13] >> 7}')

    # ------------------------------------------------------------ bus
    def latch_address(self, a):
        self.addr = a & 0x7F

    def read(self, now):
        if self.mode == 'absent':
            return 0xFF
        self.advance(now)
        a = self.addr
        v = self.reg[a]
        if a == 10:
            v &= 0x7F                  # UIP never seen set
        if a == 12:
            self.reg[12] = 0           # reading C clears the flags
        return v

    def write(self, now, v):
        if self.mode == 'absent':
            return
        self.advance(now)
        a = self.addr
        if a in (12, 13):
            return                     # read-only
        if a == 10:
            v &= 0x7F
        old = self.reg[a]
        self.reg[a] = v
        self.writes += 1
        if a < 14 and old != v:
            self.log('rtc', f'write reg {a} = ${v:02X} (was ${old:02X})')

    # ------------------------------------------------------------ state
    def to_json(self):
        return {'reg': self.reg.hex(), 'mode': self.mode}

    def from_json(self, d):
        self.reg = bytearray.fromhex(d['reg'])


class I2CEEPROM:
    """24Cxx serial EEPROM as a bit-level I2C slave. Device code 1010; for
    parts above 2 Kbit the A8-A10 bits ride in the device-select byte."""

    def __init__(self, log, size=256, page=16):
        self.log = log
        self.size = size
        self.page = page
        self.mem = bytearray([0xFF]) * size
        self.sda_out = 1               # 0 = slave pulls SDA low
        self.scl = 1
        self.sda = 1
        self.state = 'idle'
        self.ptr = 0
        self.writes = 0

    def _start(self):
        self.state = 'rx'
        self.bits = 0
        self.shreg = 0
        self.nbyte = 0
        self.ack_phase = False
        self.sda_out = 1

    def update(self, scl, sda_master):
        """New line levels from the master. SDA is wired-AND."""
        sda = sda_master & self.sda_out
        if scl and self.scl and sda != self.sda:
            if not sda:
                self._start()          # START / repeated START
            else:
                self.state = 'idle'    # STOP
                self.sda_out = 1
            self.sda = sda
            return
        if scl and not self.scl:
            self._rise(sda)
        elif not scl and self.scl:
            self._fall()
        self.scl = scl
        self.sda = sda_master & self.sda_out

    def line(self, sda_master):
        return sda_master & self.sda_out

    def _rise(self, sda):
        if self.state == 'rx' and not self.ack_phase:
            self.shreg = ((self.shreg << 1) | sda) & 0xFF
            self.bits += 1
        elif self.state == 'tx' and self.bits == 8:
            self.master_ack = (sda == 0)

    def _fall(self):
        if self.state == 'rx':
            if self.ack_phase:
                self.ack_phase = False
                self.sda_out = 1
                self.bits = 0
                if getattr(self, 'go_tx', False):
                    self.go_tx = False
                    self.state = 'tx'
                    self._load()
            elif self.bits == 8:
                ack = self._byte(self.shreg)
                self.shreg = 0
                self.ack_phase = True
                self.sda_out = 0 if ack else 1
                if not ack:
                    self.state = 'ignore'
        elif self.state == 'tx':
            self.bits += 1
            if self.bits < 8:
                self.sda_out = (self.txbyte >> (7 - self.bits)) & 1
            elif self.bits == 8:
                self.sda_out = 1       # release for the master's ACK
            else:
                if self.master_ack:
                    self.ptr = (self.ptr + 1) % self.size
                    self._load()
                else:
                    self.state = 'ignore'
                    self.sda_out = 1

    def _load(self):
        self.txbyte = self.mem[self.ptr % self.size]
        self.bits = 0
        self.sda_out = (self.txbyte >> 7) & 1

    def _byte(self, b):
        n = self.nbyte
        self.nbyte += 1
        if n == 0:
            if b & 0xF0 != 0xA0:
                return False
            self.block = (b >> 1) & 7
            if b & 1:
                self.go_tx = True
            return True
        if n == 1:
            self.ptr = ((self.block << 8) | b) % self.size
            return True
        base = self.ptr - self.ptr % self.page
        self.mem[self.ptr] = b
        self.writes += 1
        self.log('i2c', f'serial EEPROM write ${self.ptr:03X} = ${b:02X}')
        self.ptr = base + (self.ptr + 1) % self.page
        return True

    def to_json(self):
        return {'mem': self.mem.hex()}

    def from_json(self, d):
        self.mem = bytearray.fromhex(d['mem'])

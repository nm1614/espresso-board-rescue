# SPDX-License-Identifier: GPL-3.0-or-later
"""
mcu_az.py - Freescale HC08AZ-family microcontroller model around the CPU08 core.

Two memory-map variants:
  'AZ60A' : MC68HC908AZ60A (board 1). 2 KB RAM, 60 KB flash, 2 x 512 B EEPROM.
  'AZ0'   : MC68HC08AZ0 (board 2). ROM-less: $8000-$FFFF (and the other non-
            internal space) is the external bus, where board 2 has its EPROM.
            1 KB RAM at $0050-$044F, 512 B EEPROM at $0800-$09FF.

Register addresses, vector table, prescalers, CONFIG-1, EE1CR, SCI and PLL
behaviour follow the MC68HC908AZ60A data sheet (Rev. 6) and the MC68HC08AZ32A
data sheet. The AZ0 is assumed to share the AZ60A I/O map and vector table;
programs running on the real chip agree with that so far.

Peripherals are cycle-scheduled, not stepped per instruction: each one knows
the bus cycle of its next event, and WAIT fast-forwards to the earliest one.
"""
import heapq
import math

from .cpu08 import CPU08

INF = float('inf')

# Vector addresses (AZ60A table 2-1). Higher address = higher priority.
VEC = {
    'TIMA_CH5': 0xFFCC, 'TIMA_CH4': 0xFFCE, 'ADC': 0xFFD0, 'KBD': 0xFFD2,
    'SCI_TX': 0xFFD4, 'SCI_RX': 0xFFD6, 'SCI_ERR': 0xFFD8,
    'CAN_TX': 0xFFDA, 'CAN_RX': 0xFFDC, 'CAN_ERR': 0xFFDE, 'CAN_WU': 0xFFE0,
    'SPI_TX': 0xFFE2, 'SPI_RX': 0xFFE4,
    'TIMB_OVF': 0xFFE6, 'TIMB_CH1': 0xFFE8, 'TIMB_CH0': 0xFFEA,
    'TIMA_OVF': 0xFFEC, 'TIMA_CH3': 0xFFEE, 'TIMA_CH2': 0xFFF0,
    'TIMA_CH1': 0xFFF2, 'TIMA_CH0': 0xFFF4, 'PIT': 0xFFF6, 'PLL': 0xFFF8,
    'IRQ': 0xFFFA, 'SWI': 0xFFFC, 'RESET': 0xFFFE,
}
VEC_NAME = {v: k for k, v in VEC.items()}

# Ports: letter -> (data addr, ddr addr, implemented-bit mask)
PORTS = {
    'A': (0x00, 0x04, 0xFF), 'B': (0x01, 0x05, 0xFF), 'C': (0x02, 0x06, 0x3F),
    'D': (0x03, 0x07, 0xFF), 'E': (0x08, 0x0C, 0xFF), 'F': (0x09, 0x0D, 0x7F),
    'G': (0x0A, 0x0E, 0x07), 'H': (0x0B, 0x0F, 0x03),
}

REG_NAMES = {
    0x00: 'PTA', 0x01: 'PTB', 0x02: 'PTC', 0x03: 'PTD', 0x04: 'DDRA',
    0x05: 'DDRB', 0x06: 'DDRC', 0x07: 'DDRD', 0x08: 'PTE', 0x09: 'PTF',
    0x0A: 'PTG', 0x0B: 'PTH', 0x0C: 'DDRE', 0x0D: 'DDRF', 0x0E: 'DDRG',
    0x0F: 'DDRH', 0x10: 'SPCR', 0x11: 'SPSCR', 0x12: 'SPDR', 0x13: 'SCC1',
    0x14: 'SCC2', 0x15: 'SCC3', 0x16: 'SCS1', 0x17: 'SCS2', 0x18: 'SCDR',
    0x19: 'SCBR', 0x1A: 'ISCR', 0x1B: 'KBSCR', 0x1C: 'PCTL', 0x1D: 'PBWC',
    0x1E: 'PPG', 0x1F: 'CONFIG1', 0x20: 'TASC', 0x21: 'KBIER',
    0x22: 'TACNTH', 0x23: 'TACNTL', 0x24: 'TAMODH', 0x25: 'TAMODL',
    0x38: 'ADSCR', 0x39: 'ADR', 0x3A: 'ADICLK', 0x3B: 'BARD', 0x3C: 'BCR1',
    0x3D: 'BCR2', 0x3E: 'BSVR', 0x3F: 'BDR', 0x40: 'TBSC', 0x41: 'TBCNTH',
    0x42: 'TBCNTL', 0x43: 'TBMODH', 0x44: 'TBMODL', 0x4B: 'PSC',
    0x4C: 'PCNTH', 0x4D: 'PCNTL', 0x4E: 'PMODH', 0x4F: 'PMODL',
    0xFE00: 'SBSR', 0xFE01: 'SRSR', 0xFE03: 'SBFCR', 0xFE08: 'FL2CR',
    0xFE09: 'CONFIG2', 0xFE0C: 'BRKH', 0xFE0D: 'BRKL', 0xFE0E: 'BRKSCR',
    0xFE0F: 'LVISR', 0xFE10: 'EE1DIVHNVR', 0xFE11: 'EE1DIVLNVR',
    0xFE1A: 'EE1DIVH', 0xFE1B: 'EE1DIVL', 0xFE1C: 'EE1NVR', 0xFE1D: 'EE1CR',
    0xFE1F: 'EE1ACR', 0xFFFF: 'COPCTL',
}
for _i in range(6):
    REG_NAMES[0x26 + 3 * _i] = f'TASC{_i}'
    REG_NAMES[0x27 + 3 * _i] = f'TACH{_i}H'
    REG_NAMES[0x28 + 3 * _i] = f'TACH{_i}L'
for _i in range(2):
    REG_NAMES[0x45 + 3 * _i] = f'TBSC{_i}'
    REG_NAMES[0x46 + 3 * _i] = f'TBCH{_i}H'
    REG_NAMES[0x47 + 3 * _i] = f'TBCH{_i}L'


# ====================================================================== timers
class Timer16:
    """TIMA / TIMB / PIT: 16-bit up-counter with prescaler, modulo and
    optional output-compare/PWM channels. SC layout (all three):
    bit7 flag, bit6 int enable, bit5 stop, bit4 reset, bits2-0 prescaler."""

    def __init__(self, mcu, name, sc_addr, cnt_addr, mod_addr, ch_addrs,
                 vec_ovf, vec_ch, ch_pins=()):
        self.mcu, self.name = mcu, name
        self.sc_addr, self.cnt_addr, self.mod_addr = sc_addr, cnt_addr, mod_addr
        self.ch_addrs = ch_addrs          # list of channel SC addresses
        self.vec_ovf, self.vec_ch = vec_ovf, vec_ch
        self.ch_pins = ch_pins
        self.reset()

    def reset(self):
        self.sc = 0x20
        self.mod = 0xFFFF
        self.cnt0 = 0
        self.t0 = self.mcu.cycles
        self.chsc = [0] * len(self.ch_addrs)
        self.ch = [0xFFFF] * len(self.ch_addrs)
        self.next_event = INF
        self.last_pwm = {}

    # counter bookkeeping ------------------------------------------------
    def presc(self):
        ps = self.sc & 7
        return 64 if ps == 7 else (1 << ps)

    def running(self):
        return not (self.sc & 0x20)

    def counter(self, now=None):
        if not self.running():
            return self.cnt0
        now = self.mcu.cycles if now is None else now
        steps = (now - self.t0) // self.presc()
        return self._adv(self.cnt0, steps)

    def _adv(self, cnt, steps):
        period = self.mod + 1
        if cnt <= self.mod:
            return (cnt + steps) % period
        # counter above modulo: runs to $FFFF, wraps to 0, then obeys modulo
        to_wrap = 0x10000 - cnt
        if steps < to_wrap:
            return cnt + steps
        return (steps - to_wrap) % period

    def sync(self):
        """Re-base so that t0 = now (keeps the prescaler phase approximate)."""
        if self.running():
            p = self.presc()
            now = self.mcu.cycles
            steps = (now - self.t0) // p
            self.cnt0 = self._adv(self.cnt0, steps)
            self.t0 += steps * p

    def _steps_to(self, cnt, target):
        """Counter steps from `cnt` until the counter next equals `target`
        (strictly in the future), or INF."""
        if target > self.mod:
            return INF
        if cnt <= self.mod:
            d = (target - cnt) % (self.mod + 1)
            return d if d else self.mod + 1
        return (0x10000 - cnt) + target

    def _steps_to_rollover(self, cnt):
        """Steps until the counter goes MOD -> 0 (that transition sets the
        overflow flag). Returns (steps, sets_flag)."""
        if cnt <= self.mod:
            return self.mod - cnt + 1, True
        return 0x10000 - cnt, False           # above MOD: wraps at $FFFF

    def schedule(self):
        if not self.running():
            self.next_event = INF
            return
        best, _ = self._steps_to_rollover(self.cnt0)
        for i, sc in enumerate(self.chsc):
            if sc & 0x30:                     # output compare / PWM mode
                s = self._steps_to(self.cnt0, self.ch[i])
                if s < best:
                    best = s
        self.next_event = self.t0 + best * self.presc()

    def process(self, now):
        p = self.presc()
        while self.running():
            self.schedule()
            if self.next_event > now:
                return
            steps = (self.next_event - self.t0) // p
            ro, flag = self._steps_to_rollover(self.cnt0)
            new = 0 if steps == ro else self._adv(self.cnt0, steps)
            self.t0 = self.next_event
            self.cnt0 = new
            if steps == ro and flag:
                self.sc |= 0x80               # overflow flag (TOF/POF)
                self.mcu.irq_dirty = True
            for i, sc in enumerate(self.chsc):
                if sc & 0x30 and self.ch[i] == new:
                    self.chsc[i] |= 0x80      # channel flag
                    self.mcu.irq_dirty = True
        self.schedule()

    # interrupt sources ---------------------------------------------------
    def pending(self, out):
        if (self.sc & 0xC0) == 0xC0:
            out.append(self.vec_ovf)
        for i, sc in enumerate(self.chsc):
            if (sc & 0xC0) == 0xC0:
                out.append(self.vec_ch[i])

    # PWM reporting -------------------------------------------------------
    def report_pwm(self):
        if not self.ch_pins:
            return
        bus = self.mcu.bus_hz()
        for i, sc in enumerate(self.chsc):
            pin = self.ch_pins[i]
            info = None
            if self.running() and (sc & 0x30) and (sc & 0x0C):
                freq = bus / self.presc() / (self.mod + 1)
                if sc & 0x02:                       # TOVx: PWM
                    duty = min(self.ch[i] + 1, self.mod + 1) / (self.mod + 1)
                    info = ('pwm', round(freq, 2), round(duty, 3))
                elif (sc & 0x0C) == 0x04:           # toggle on compare
                    info = ('toggle', round(freq / 2, 2), 0.5)
                else:
                    info = ('compare', round(freq, 2), None)
            if self.last_pwm.get(pin) != info:
                self.last_pwm[pin] = info
                self.mcu.board.on_pwm(pin, info)

    # register access -----------------------------------------------------
    def read(self, a):
        if a == self.sc_addr:
            return self.sc & 0xE7
        if a == self.cnt_addr:
            return self.counter() >> 8
        if a == self.cnt_addr + 1:
            return self.counter() & 0xFF
        if a == self.mod_addr:
            return self.mod >> 8
        if a == self.mod_addr + 1:
            return self.mod & 0xFF
        for i, ca in enumerate(self.ch_addrs):
            if a == ca:
                return self.chsc[i]
            if a == ca + 1:
                return self.ch[i] >> 8
            if a == ca + 2:
                return self.ch[i] & 0xFF
        return 0

    def write(self, a, v):
        self.sync()
        if a == self.sc_addr:
            flag = self.sc & 0x80 if v & 0x80 else 0   # write 0 clears flag
            if v & 0x10:                                # TRST
                self.cnt0 = 0
                self.t0 = self.mcu.cycles
            was_running = self.running()
            self.sc = flag | (v & 0x67)
            if self.running() and not was_running:
                self.t0 = self.mcu.cycles
        elif a == self.mod_addr:
            self.mod = (v << 8) | (self.mod & 0xFF)
        elif a == self.mod_addr + 1:
            self.mod = (self.mod & 0xFF00) | v
        elif a in (self.cnt_addr, self.cnt_addr + 1):
            pass                                         # counter is read-only
        else:
            for i, ca in enumerate(self.ch_addrs):
                if a == ca:
                    flag = self.chsc[i] & 0x80 if v & 0x80 else 0
                    self.chsc[i] = flag | (v & 0x7F)
                elif a == ca + 1:
                    self.ch[i] = (v << 8) | (self.ch[i] & 0xFF)
                elif a == ca + 2:
                    self.ch[i] = (self.ch[i] & 0xFF00) | v
        self.mcu.irq_dirty = True
        self.schedule()
        self.mcu.reschedule()
        self.report_pwm()


# ========================================================================= SCI
class SCI:
    """Asynchronous SCI. Baud = f_crystal / (64 * PD * BD) (data sheet 18.8.7).
    Transmitted frames go to board.sci_tx(byte, bit8); the board feeds the
    receiver with mcu.sci.feed(byte, bit8)."""
    PD = (1, 3, 4, 13)

    def __init__(self, mcu):
        self.mcu = mcu
        self.rxq = []
        self.reset()

    def reset(self):
        self.scc1 = self.scc2 = self.scc3 = 0
        self.scs1 = 0xC0          # SCTE, TC
        self.scs2 = 0
        self.scbr = 0
        self.rdr = 0
        self.tdr = None           # byte waiting in SCDR
        self.shift = None         # (byte, bit8) being shifted out
        self.tx_done = INF
        self.rx_done = INF
        self.next_event = INF
        self.scs1_read = False

    def frame_cycles(self):
        pd = self.PD[(self.scbr >> 4) & 3]
        bd = 1 << (self.scbr & 7)
        bits = 11 if self.scc1 & 0x10 else 10
        # convert crystal-clock time to bus cycles
        return max(1, int(bits * 64 * pd * bd * self.mcu.bus_hz() / self.mcu.xtal_hz))

    def baud(self):
        pd = self.PD[(self.scbr >> 4) & 3]
        bd = 1 << (self.scbr & 7)
        return self.mcu.xtal_hz / (64 * pd * bd)

    def enabled(self):
        return bool(self.scc1 & 0x40)

    def schedule(self):
        self.next_event = min(self.tx_done, self.rx_done)

    def start_tx(self):
        if self.shift is None and self.tdr is not None:
            self.shift = (self.tdr, (self.scc3 >> 6) & 1)
            self.tdr = None
            self.scs1 |= 0x80          # SCDR empty again
            self.tx_done = self.mcu.cycles + self.frame_cycles()
            self.mcu.irq_dirty = True

    def feed(self, byte, bit8=0):
        """Queue a byte for the MCU's receiver (from the RS-485 side)."""
        self.rxq.append((byte & 0xFF, bit8 & 1))
        if self.rx_done == INF:
            self.rx_done = self.mcu.cycles + self.frame_cycles()
            self.schedule()
            self.mcu.reschedule()

    def process(self, now):
        if self.tx_done <= now:
            byte, b8 = self.shift
            self.shift = None
            self.tx_done = INF
            if self.enabled() and self.scc2 & 0x08:
                self.mcu.board.sci_tx(byte, b8 if self.scc1 & 0x10 else None)
            self.start_tx()
            if self.shift is None:
                self.scs1 |= 0x40      # TC
            self.mcu.irq_dirty = True
        if self.rx_done <= now:
            self.rx_done = INF
            if self.rxq:
                byte, b8 = self.rxq.pop(0)
                if self.enabled() and self.scc2 & 0x04:
                    if self.scs1 & 0x20:
                        self.scs1 |= 0x08          # overrun
                    else:
                        self.rdr = byte
                        self.scc3 = (self.scc3 & 0x7F) | (b8 << 7)
                        self.scs1 |= 0x20          # SCRF
                    self.mcu.irq_dirty = True
            if self.rxq:
                self.rx_done = now + self.frame_cycles()
        self.schedule()

    def pending(self, out):
        s, c2, c3 = self.scs1, self.scc2, self.scc3
        if (c2 & 0x80 and s & 0x80) or (c2 & 0x40 and s & 0x40):
            out.append(VEC['SCI_TX'])
        if (c2 & 0x20 and s & 0x20) or (c2 & 0x10 and s & 0x10):
            out.append(VEC['SCI_RX'])
        if (c3 & 0x08 and s & 0x08) or (c3 & 0x04 and s & 0x04) or \
                (c3 & 0x02 and s & 0x02) or (c3 & 0x01 and s & 0x01):
            out.append(VEC['SCI_ERR'])

    def read(self, a):
        if a == 0x13:
            return self.scc1
        if a == 0x14:
            return self.scc2
        if a == 0x15:
            return self.scc3
        if a == 0x16:
            self.scs1_read = True
            return self.scs1
        if a == 0x17:
            return self.scs2
        if a == 0x18:
            v = self.rdr
            if self.scs1_read:
                self.scs1 &= ~0x2F & 0xFF   # clear SCRF, IDLE, OR, NF, FE, PE
                self.mcu.irq_dirty = True
            self.scs1_read = False
            return v
        if a == 0x19:
            return self.scbr
        return 0

    def write(self, a, v):
        if a == 0x13:
            self.scc1 = v
        elif a == 0x14:
            if v & 0x08 and not self.scc2 & 0x08:
                self.scs1 |= 0xC0      # TE rising: SCTE/TC set (preamble)
            self.scc2 = v
        elif a == 0x15:
            self.scc3 = (self.scc3 & 0x80) | (v & 0x7F)
        elif a == 0x18:
            self.scs1 &= ~0xC0 & 0xFF
            self.tdr = v
            self.start_tx()
        elif a == 0x19:
            self.scbr = v & 0x37
        self.mcu.irq_dirty = True
        self.schedule()
        self.mcu.reschedule()


# ===================================================================== EEPROM
class EEPROM:
    """EEPROM-1 at $0800-$09FF with EE1CR ($FE1D): UNUSED 0 EEOFF EERAS1
    EERAS0 EELAT AUTO EEPGM. Programming ANDs the latched byte in; erase sets
    to $FF (byte / 128-byte block / bulk)."""
    BASE, SIZE = 0x0800, 0x200

    def __init__(self, mcu, base=0x0800, ctrl=0xFE1D, name='EEPROM-1'):
        self.mcu, self.BASE, self.ctrl_addr, self.name = mcu, base, ctrl, name
        self.reset()

    def reset(self):
        self.cr = 0
        self.latch = None          # (addr, data)
        self.divh = self.divl = 0
        self.nvr = 0xF0
        self.acr = 0xF0

    def write_array(self, a, v):
        if self.cr & 0x04:         # EELAT
            self.latch = (a, v)
        else:
            self.mcu.note(f'{self.name}: write ${a:04X}=${v:02X} ignored (EELAT=0)')

    def write_cr(self, v):
        old = self.cr
        if (old & 0x05) == 0x05 and not (v & 0x05):
            v |= 0x04              # clearing EEPGM and EELAT together clears only EEPGM
        if v & 0x01 and not old & 0x01:
            if not v & 0x04 or self.latch is None:
                v &= ~0x01         # EEPGM cannot be set without a latched write
            else:
                self.execute(v)
                if v & 0x02:       # AUTO: EEPGM clears itself
                    v &= ~0x01
        self.cr = v & 0xBF

    def execute(self, cr):
        mem = self.mcu.mem
        a, d = self.latch
        mode = (cr >> 3) & 3
        if mode == 0:
            mem[a] &= d
            what = f'program ${a:04X} <- ${d:02X} (now ${mem[a]:02X})'
        elif mode == 1:
            mem[a] = 0xFF
            what = f'erase byte ${a:04X}'
        elif mode == 2:
            start = self.BASE + ((a - self.BASE) & ~0x7F)
            for i in range(start, start + 128):
                mem[i] = 0xFF
            what = f'erase block ${start:04X}-${start + 127:04X}'
        else:
            for i in range(self.BASE, self.BASE + self.SIZE):
                mem[i] = 0xFF
            what = 'bulk erase'
        self.mcu.eeprom_dirty = True
        self.mcu.log('eeprom', what)


# ======================================================================== MCU
class AZ:
    def __init__(self, variant, board, xtal_hz=4_915_200):
        assert variant in ('AZ60A', 'AZ0')
        self.variant = variant
        self.board = board
        self.xtal_hz = xtal_hz
        self.cycles = 0
        self.mem = bytearray([0xFF]) * 0x10000
        self.rd_hook = [None] * 0x10000
        self.wr_hook = [None] * 0x10000
        self.events = []           # heap of (cycle, seq, fn)
        self._seq = 0
        self.irq_dirty = True
        self._pending = None
        self.eeprom_dirty = False
        self.notes = set()
        self.reset_count = 0
        self.porlatch = {p: 0 for p in PORTS}
        self.ddr = {p: 0 for p in PORTS}
        self.regs = {}             # plain storage registers
        self.tima = Timer16(self, 'TIMA', 0x20, 0x22, 0x24,
                            [0x26 + 3 * i for i in range(6)], VEC['TIMA_OVF'],
                            [VEC['TIMA_CH0'], VEC['TIMA_CH1'], VEC['TIMA_CH2'],
                             VEC['TIMA_CH3'], VEC['TIMA_CH4'], VEC['TIMA_CH5']],
                            ch_pins=('PTE2/TACH0', 'PTE3/TACH1', 'PTF0/TACH2',
                                     'PTF1/TACH3', 'PTF2/TACH4', 'PTF3/TACH5'))
        self.timb = Timer16(self, 'TIMB', 0x40, 0x41, 0x43, [0x45, 0x48],
                            VEC['TIMB_OVF'], [VEC['TIMB_CH0'], VEC['TIMB_CH1']],
                            ch_pins=('PTF4/TBCH0', 'PTF5/TBCH1'))
        self.pit = Timer16(self, 'PIT', 0x4B, 0x4C, 0x4E, [], VEC['PIT'], [])
        self.sci = SCI(self)
        self.ee1 = EEPROM(self)
        self.peripherals = [self.tima, self.timb, self.pit, self.sci]
        self._seg_cycles = 0
        self._seg_time = 0.0
        self._bus_hz = xtal_hz / 4
        self._build_map()
        self.cpu = CPU08(self)
        self.breakpoints = set()
        self.trace_fn = None
        self.halted = None

    # ----------------------------------------------------------------- map
    def _build_map(self):
        rd, wr = self.rd_hook, self.wr_hook
        rom_w = self._rom_write
        for a in range(0x10000):
            wr[a] = rom_w           # default: read-only (ROM/flash/ext)
        # RAM
        ram = [(0x0050, 0x0450)]
        if self.variant == 'AZ60A':
            ram.append((0x0A00, 0x0E00))
        for lo, hi in ram:
            for a in range(lo, hi):
                wr[a] = None
        # I/O registers
        for a in range(0x0000, 0x0050):
            rd[a] = self.io_read
            wr[a] = self.io_write
        for a in range(0xFE00, 0xFE20):
            rd[a] = self.io_read
            wr[a] = self.io_write
        wr[0xFFFF] = self.cop_write
        # EEPROM-1
        for a in range(0x0800, 0x0A00):
            wr[a] = self.ee1.write_array
        if self.variant == 'AZ60A':
            self.ee2 = EEPROM(self, base=0x0600, ctrl=0xFF7D, name='EEPROM-2')
            for a in range(0x0600, 0x0800):
                wr[a] = self.ee2.write_array
            for a in (0xFF70, 0xFF71, 0xFF7A, 0xFF7B, 0xFF7C, 0xFF7D, 0xFF7F,
                      0xFF80, 0xFF81, 0xFF88):
                rd[a] = self.io_read
                wr[a] = self.io_write
        else:
            # ROM-less part: everything outside the internal blocks is the
            # external bus; the board supplies it via ext_read/ext_write.
            internal = set(range(0x0000, 0x0450)) | set(range(0x0800, 0x0A00)) \
                | set(range(0xFE00, 0xFE20))
            for a in range(0x10000):
                if a not in internal:
                    rd[a] = None        # board copies ROM images into mem
                    wr[a] = self._ext_write
            wr[0xFFFF] = self.cop_write

    MON_MUL, MON_ADD = 167, 91

    def load(self, addr, data):
        """Place an image in memory (flash contents or external ROM)."""
        self.mem[addr:addr + len(data)] = bytes(data)
        if self.variant != 'AZ60A':
            # The AZ0's monitor ROM, $FE20-$FEFF, hides the EPROM there (data
            # sheet, Figure 4). Contents not known: a fixed junk pattern.
            for a in range(0xFE20, 0xFF00):
                self.mem[a] = (a * self.MON_MUL + self.MON_ADD) & 0xFF

    def read(self, a):
        h = self.rd_hook[a]
        if h is None:
            return self.mem[a]
        return h(a)

    def write(self, a, v):
        h = self.wr_hook[a]
        if h is None:
            self.mem[a] = v
        else:
            h(a, v)

    def _rom_write(self, a, v):
        self.note(f'write to read-only ${a:04X}=${v:02X} ignored')

    def _ext_write(self, a, v):
        self.board.ext_write(a, v)

    # ------------------------------------------------------------- clocks
    def bus_hz(self):
        return self._bus_hz

    def time(self):
        """Emulated seconds since power-on."""
        return self._seg_time + (self.cycles - self._seg_cycles) / self._bus_hz

    def _set_bus_hz(self, hz):
        if hz != self._bus_hz:
            self._seg_time = self.time()
            self._seg_cycles = self.cycles
            old = self._bus_hz
            self._bus_hz = hz
            # keep the COP deadline in real time
            if self.cop_deadline != INF:
                rem = (self.cop_deadline - self.cycles) / old
                self.cop_deadline = self.cycles + int(rem * hz)
            self.log('clock', f'bus clock {old / 1e6:.4f} -> {hz / 1e6:.4f} MHz')
            for t in (self.tima, self.timb):
                t.report_pwm()

    def update_clock(self):
        pctl = self.regs[0x1C]
        mul = (self.regs[0x1E] >> 4) or 1
        if pctl & 0x10 and pctl & 0x20:
            self._set_bus_hz(self.xtal_hz * mul / 4)
        else:
            self._set_bus_hz(self.xtal_hz / 4)

    def cycles_for(self, seconds):
        return int(seconds * self._bus_hz)

    # --------------------------------------------------------------- reset
    def power_on(self):
        self.reset('POR')

    def reset(self, cause):
        self.reset_count += 1
        self.log('reset', f'{cause} reset (#{self.reset_count})')
        self.regs = {a: 0 for a in list(range(0x50)) + list(range(0xFE00, 0xFE20))}
        self.regs.update({0x1C: 0x0F, 0x1D: 0x00, 0x1E: 0x66, 0x1F: 0x70,
                          0x1A: 0x00})
        self.regs[0xFE01] = {'POR': 0x80, 'PIN': 0x40, 'COP': 0x20,
                             'ILOP': 0x10, 'ILAD': 0x08, 'LVI': 0x02}.get(cause, 0)
        self.config1_written = False
        for p in PORTS:
            self.porlatch[p] = 0
            self.ddr[p] = 0
        for p in self.peripherals:
            p.reset()
        self.ee1.reset()
        self._seg_time = self.time()
        self._seg_cycles = self.cycles
        self._bus_hz = self.xtal_hz / 4      # PLL off after reset
        self.cop_deadline = INF
        self.cop_clear()
        self.irq_dirty = True
        self.board.on_reset(cause)
        for p in PORTS:
            self.board.port_changed(p)
        self.cpu.reset_regs()
        self.reschedule()

    def illegal(self, kind, addr):
        self.log('reset', f'illegal {kind} at ${addr:04X}')
        self.reset('ILOP' if kind == 'opcode' else 'ILAD')

    def stop_allowed(self):
        return bool(self.regs[0x1F] & 0x02)

    # ----------------------------------------------------------------- COP
    def cop_timeout_s(self):
        n = (1 << 13) - 16 if self.regs[0x1F] & 0x04 else (1 << 18) - 16
        return n / self.xtal_hz

    def cop_clear(self):
        if self.regs[0x1F] & 0x01:       # COPD
            self.cop_deadline = INF
        else:
            self.cop_deadline = self.cycles + int(self.cop_timeout_s() * self._bus_hz)
        self.cop_last_clear = self.cycles

    def cop_write(self, a, v):
        self.cop_clear()
        self.reschedule()

    # ---------------------------------------------------------- scheduling
    def schedule_at(self, seconds, fn):
        """Run fn() at emulated time `seconds`. Kept in seconds, so it stays
        right when the PLL changes the bus clock."""
        self._seq += 1
        heapq.heappush(self.events, (seconds, self._seq, fn))
        self.reschedule()

    def reschedule(self):
        n = self.cop_deadline
        for p in self.peripherals:
            if p.next_event < n:
                n = p.next_event
        if self.events:
            c = self.cycles + max(0, math.ceil((self.events[0][0] - self.time())
                                               * self._bus_hz))
            if c < n:
                n = c
        self.next_event = n

    def process_events(self):
        now = self.cycles
        for p in self.peripherals:
            if p.next_event <= now:
                p.process(now)
        t = self.time() + 0.5 / self._bus_hz
        while self.events and self.events[0][0] <= t:
            _, _, fn = heapq.heappop(self.events)
            fn()
        if self.cop_deadline <= now:
            self.log('reset', f'COP watchdog timeout ({self.cop_timeout_s() * 1e3:.1f} ms '
                     f'without a write to $FFFF), last cleared at cycle {self.cop_last_clear}')
            self.reset('COP')
        self.reschedule()

    # ---------------------------------------------------------- interrupts
    def pending_vector(self):
        if self.irq_dirty:
            out = []
            for p in self.peripherals:
                p.pending(out)
            if self.board.irq_level() == 0 and not self.regs[0x1A] & 0x02:
                out.append(VEC['IRQ'])
            adscr = self.regs[0x38]
            if adscr & 0xC0 == 0xC0:
                out.append(VEC['ADC'])
            self._pending = max(out) if out else None
            self.irq_dirty = False
        return self._pending

    def irq_pin(self):
        return self.board.irq_level()

    # ------------------------------------------------------------- I/O map
    def port_value(self, p):
        """What the MCU drives on port p: (latch, ddr)."""
        return self.porlatch[p], self.ddr[p]

    def io_read(self, a):
        self.irq_dirty = True
        if a < 0x10:
            for p, (da, dd, mask) in PORTS.items():
                if a == da:
                    ddr = self.ddr[p]
                    pins = self.board.port_input(p)
                    return ((self.porlatch[p] & ddr) | (pins & ~ddr)) & mask
                if a == dd:
                    return self.ddr[p]
        if 0x13 <= a <= 0x19:
            return self.sci.read(a)
        if 0x20 <= a <= 0x37 and a != 0x21:
            return self.tima.read(a)
        if 0x40 <= a <= 0x4A:
            return self.timb.read(a)
        if 0x4B <= a <= 0x4F:
            return self.pit.read(a)
        if a == 0x1C:
            return self.regs[a] | 0x0F
        if a == 0x1D:
            v = self.regs[a] & 0xB0
            if self.regs[0x1C] & 0x20:
                v |= 0x40          # LOCK: PLL locks instantly here
            return v
        if a == 0x11:
            return self.regs.get(0x11, 0) | 0x08     # SPTE always set
        if a == 0x12:
            self.regs[0x11] = self.regs.get(0x11, 0) & 0x7F
            return self.regs.get(0x12, 0xFF)
        if a == 0xFE1D:
            return self.ee1.cr
        if self.variant == 'AZ60A' and a == 0xFF7D:
            return self.ee2.cr
        return self.regs.get(a, 0xFF)

    def io_write(self, a, v):
        self.irq_dirty = True
        if a < 0x10:
            for p, (da, dd, mask) in PORTS.items():
                if a == da:
                    self.porlatch[p] = v & mask
                    self.board.port_changed(p)
                    return
                if a == dd:
                    self.ddr[p] = v & mask
                    self.board.port_changed(p)
                    return
        if 0x13 <= a <= 0x19:
            self.sci.write(a, v)
            return
        if 0x20 <= a <= 0x37 and a != 0x21:
            self.tima.write(a, v)
            return
        if 0x40 <= a <= 0x4A:
            self.timb.write(a, v)
            return
        if 0x4B <= a <= 0x4F:
            self.pit.write(a, v)
            return
        if a == 0x1F:
            if self.config1_written:
                self.note('CONFIG1 written twice (write-once register)')
                return
            self.config1_written = True
            self.regs[a] = v
            self.log('config', f'CONFIG1=${v:02X}')
            self.cop_clear()
            self.reschedule()
            return
        if a == 0x1C:
            old = self.regs[a]
            if v & 0x10 and not v & 0x20:
                v &= ~0x10         # BCS needs PLLON
            if old & 0x10 and not v & 0x20:
                v |= 0x20          # PLLON can't clear while BCS set
            self.regs[a] = (v & 0xF0) | 0x0F
            self.update_clock()
            self.reschedule()
            return
        if a == 0x1E:
            self.regs[a] = v
            if self.regs[0x1C] & 0x10:
                self.note('PPG written while BCS set (ignored by hardware)')
            return
        if a == 0x12:              # SPI transfer completes immediately
            self.regs[0x12] = self.board.spi_transfer(v) & 0xFF
            self.regs[0x11] = self.regs.get(0x11, 0) | 0x80
            return
        if a == 0x38:              # ADC: start conversion, done immediately
            ch = v & 0x1F
            self.regs[0x39] = self.board.adc(ch) & 0xFF
            self.regs[a] = (v & 0x7F) | 0x80
            return
        if a == 0xFE1D:
            self.ee1.write_cr(v)
            return
        if self.variant == 'AZ60A' and a == 0xFF7D:
            self.ee2.write_cr(v)
            return
        if a == 0xFE01:
            return                 # SRSR is read-only
        self.regs[a] = v

    # ----------------------------------------------------------- logging
    def log(self, kind, msg):
        self.board.log(self.time(), kind, msg)

    def note(self, msg):
        """Log a message once per distinct text (avoids floods)."""
        if msg not in self.notes:
            self.notes.add(msg)
            self.log('note', msg)

    # ----------------------------------------------------------------- run
    def run(self, seconds=None, cycles=None, until=None):
        """Run for `seconds` of emulated time (or `cycles`), or until
        until(mcu) is true (checked after each instruction) or a breakpoint.
        Returns the reason it stopped."""
        if cycles is None:
            # the bus clock can change (PLL), so run in slices until the
            # emulated time is reached
            target = self.time() + seconds
            while True:
                left = target - self.time()
                if left <= 0:
                    return 'time'
                r = self.run(cycles=max(1, self.cycles_for(left)), until=until)
                if r != 'time':
                    return r
        end = self.cycles + cycles
        cpu = self.cpu
        step = cpu.step
        bps = self.breakpoints
        trace = self.trace_fn
        self.halted = None
        while self.cycles < end:
            if bps and cpu.pc in bps and not cpu.waiting:
                self.halted = f'breakpoint ${cpu.pc:04X}'
                return self.halted
            if trace is not None and not cpu.waiting:
                trace(self)
            c = step()
            if c:
                self.cycles += c
            else:                  # WAIT/STOP: jump to the next event
                nxt = self.next_event
                if nxt == INF or nxt > end:
                    self.cycles = end
                    break
                self.cycles = max(self.cycles + 1, nxt)
            if self.cycles >= self.next_event:
                self.process_events()
            if until is not None and until(self):
                self.halted = 'condition'
                return self.halted
        return 'time'

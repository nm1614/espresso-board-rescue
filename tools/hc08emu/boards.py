# SPDX-License-Identifier: GPL-3.0-or-later
"""
boards.py - the two espresso machine controller boards of ../../README.md
around the HC08AZ model.

Board2: MC68HC08AZ0 (ROM-less) + 27C010 EPROM (4 x 32 KB banks, a DIP switch
        picks A15/A16) + M48T86 clock + 24Cxx I2C EEPROM. Give it any 128 KB
        image. This repository has no image of the maker's firmware.
Board1: MC68HC908AZ60A with internal flash; the model boots any image you give it.

How board 2 is wired, as far as it matters here:
  PTA0-7   8-bit data bus (clock chip, latches, keypad)
  PTD0/1/2 clock chip AS / RD(DS) / WR(R/W)        (Intel bus mode)
  PTD3-5   3-bit device select, PTD6 = strobe (active low), '138-style:
             code 0: output latch "OUT0"
             code 1: output latch "OUT1"
             code 3: PTB0-2 picks panel LED latch 0-5;
                     with PTB0-3 = 1111 the same strobe reads the keypad
             code 5: clock chip select
  PTB5/6   inputs
  PTC0-3   config inputs
  PTC4/5   I2C SDA / SCL, serial EEPROM at $A0
  PTE0/1   SCI TxD/RxD -> RS-485
  PTF0-3   group flowmeters
  PTG0-2, PTH0  four more keys, active low
  PTH1     heater enable (high = heating allowed)
  PTE3/TACH1 beeper; PTF5/TBCH1 keypad scan clock (1 kHz)
"""
import json

from .devices import M48T86, I2CEEPROM
from .mcu_az import AZ


class BaseBoard:
    name = 'board'

    def __init__(self, verbose=True, quiet_kinds=()):
        self.events = []
        self.verbose = verbose
        self.quiet_kinds = set(quiet_kinds)
        self.inputs = {p: 0xFF for p in 'ABCDEFGH'}
        self.sci_out = []
        self.mcu = None
        self.watch = {}

    # ------------------------------------------------------------ logging
    def log(self, t, kind, msg):
        self.events.append((t, kind, msg))
        if self.verbose and kind not in self.quiet_kinds:
            print(f'[{t:10.4f}s] {kind:8s} {msg}')

    # ------------------------------------------------------- MCU callbacks
    def on_reset(self, cause):
        pass

    def port_input(self, p):
        return self.inputs[p]

    def port_changed(self, p):
        pass

    def ext_write(self, a, v):
        self.mcu.note(f'external-bus write ${a:04X}=${v:02X} (nothing mapped)')

    def sci_tx(self, byte, bit8):
        self.sci_out.append((self.mcu.time(), byte, bit8))
        b8 = '' if bit8 is None else f' bit8={bit8}'
        self.log(self.mcu.time(), 'sci-tx', f'${byte:02X}{b8}')

    def spi_transfer(self, v):
        return 0xFF

    def adc(self, ch):
        return 0x80

    def irq_level(self):
        return 1

    def on_pwm(self, pin, info):
        if info is None:
            msg = f'{pin}: off'
        else:
            kind, freq, duty = info
            msg = f'{pin}: {kind} {freq} Hz' + (f' duty {duty:.0%}' if duty else '')
        self.log(self.mcu.time(), 'pwm', msg)

    # -------------------------------------------------------------- pins
    def pin_out(self, p, bit):
        """Level the MCU drives on pin p<bit> (None if the pin is an input)."""
        latch, ddr = self.mcu.port_value(p)
        if not (ddr >> bit) & 1:
            return None
        return (latch >> bit) & 1

    def watch_pin(self, label, p, bit):
        self.watch[(p, bit)] = [label, None]

    def check_watches(self, p):
        for (wp, bit), w in self.watch.items():
            if wp != p:
                continue
            lvl = self.pin_out(p, bit)
            if lvl != w[1]:
                w[1] = lvl
                self.log(self.mcu.time(), 'pin',
                         f'{w[0]} (PT{p}{bit}) -> {"input" if lvl is None else lvl}')


ROW_LATE = 40e-6


class Board2(BaseBoard):
    name = 'board2'

    def __init__(self, eprom, bank=0, rtc_mode='ok', xtal_hz=4_915_200,
                 verbose=True, quiet_kinds=('sci-tx',), seed=1, scan_clock=True):
        super().__init__(verbose, quiet_kinds)
        self.scan_clock = scan_clock      # True: keypad rows step only with the PTF5/TBCH1 1 kHz signal
        if len(eprom) != 0x20000:
            raise ValueError('expected a 128 KB FM27C010 image')
        self.eprom = bytes(eprom)
        self.bank = bank
        self.rtc = M48T86(self._log_now, rtc_mode)
        self.see = I2CEEPROM(self._log_now, size=256)
        self.seed = seed
        self.rtc_garbage = None
        self.mcu = AZ('AZ0', self, xtal_hz)
        self.select_bank(bank)
        # default input levels (pins the MCU reads)
        self.inputs['B'] = 0xFF & ~0x40 & ~0x20   # PTB6 low (level OK), PTB5 low
        self.inputs['C'] = 0x0F                   # config inputs high = off
        self.inputs['F'] = 0x0F                   # flowmeters idle high
        self.inputs['G'] = 0x07                   # keys released (active low)
        self.inputs['H'] = 0x01
        self.flow_hz = [0.0, 0.0, 0.0, 0.0]
        self.panel_keys = [0] * 6                 # 5 key bits per panel row
        self.panel_ptr = 0
        self.latches = {}
        self.prev_d = 0xFF
        self.watch_pin('HEATER_ENABLE', 'H', 1)
        self.heater_history = []

    def _log_now(self, kind, msg):
        self.log(self.mcu.time() if self.mcu else 0.0, kind, msg)

    def select_bank(self, bank):
        self.bank = bank
        self.mcu.load(0x8000, self.eprom[bank * 0x8000:(bank + 1) * 0x8000])

    def power_on(self, state=None):
        if state:
            self.load_state(state)
        self.rtc.power_up(0.0, seed=self.seed, garbage=self.rtc_garbage)
        self.log(0.0, 'power', f'board 2 power-on, EPROM bank {self.bank}, '
                 f'RTC {self.rtc.mode}: {self.rtc.time_str()}')
        self.mcu.power_on()

    # ------------------------------------------------------------ inputs
    def port_input(self, p):
        v = self.inputs[p]
        mcu = self.mcu
        if p == 'A':
            return self._bus_read()
        if p == 'C':
            latch, ddr = mcu.port_value('C')
            sda_m = (latch >> 4) & 1 if ddr & 0x10 else 1
            scl = (latch >> 5) & 1 if ddr & 0x20 else 1
            sda = self.see.line(sda_m)
            return (v & 0x0F) | (sda << 4) | (scl << 5)
        if p == 'F' and any(self.flow_hz):
            t = mcu.time()
            for i, f in enumerate(self.flow_hz):
                if f > 0:
                    lvl = int(t * f * 2) & 1
                    v = (v & ~(1 << i)) | (lvl << i)
        return v

    def _bus_read(self):
        latch, ddr = self.mcu.port_value('D')
        d = (latch & ddr) | (~ddr & 0xFF)
        if d & 0x40:                     # no strobe: bus floats high
            return 0xFF
        code = (d >> 3) & 7
        if code == 5 and not (d & 0x02):
            return self.rtc.read(self.mcu.time())
        if code == 3:
            b = self.mcu.port_value('B')[0] & 0x0F
            if b == 0x0F:
                return self._keypad()
        self.mcu.note(f'bus read with select code {code}, PTB={self.mcu.port_value("B")[0]:02X}: '
                      f'nothing modelled, returns $FF')
        return 0xFF

    def _keypad(self):
        if self.scan_clock:
            # On the real board, reading without the PTF5 signal showed no key at
            # all: the rows are clocked by it.
            tb = self.mcu.timb
            if tb.running() and tb.chsc[1] & 0x1C:
                period = (tb.mod + 1) * tb.presc() / self.mcu.bus_hz()
                self.panel_ptr = int(self.mcu.time() / period) % 6
            row = self.panel_ptr
            # The row number moves on a little after the step, before the keys do. On the
            # machine a read 19 us after it gives the left group as row 1, and one over
            # 60 us as row 2. Where in between it changes is not known.
            if tb.running() and tb.counter() * tb.presc() / self.mcu.bus_hz() > ROW_LATE:
                return (((row + 1) % 6 + 1) << 5) | (self.panel_keys[row] & 0x1F)
        else:
            row = self.panel_ptr
            self.panel_ptr = (self.panel_ptr + 1) % 6
        return ((row + 1) << 5) | (self.panel_keys[row] & 0x1F)

    def press_key(self, key, down=True):
        """Key 0-29: panel row key//5, bit key%5 (1 = pressed on the bus).
        Keys 30-33: PTG0, PTG1, PTG2, PTH0 (active low pins)."""
        if key < 30:
            r, b = divmod(key, 5)
            if down:
                self.panel_keys[r] |= 1 << b
            else:
                self.panel_keys[r] &= ~(1 << b)
        else:
            p, b = (('G', 0), ('G', 1), ('G', 2), ('H', 0))[key - 30]
            if down:
                self.inputs[p] &= ~(1 << b)
            else:
                self.inputs[p] |= 1 << b
        self.log(self.mcu.time(), 'input', f'key {key} {"down" if down else "up"}')

    def set_input(self, p, bit, level):
        if level:
            self.inputs[p] |= 1 << bit
        else:
            self.inputs[p] &= ~(1 << bit)
        self.log(self.mcu.time(), 'input', f'PT{p}{bit} = {level}')

    # ----------------------------------------------------------- outputs
    def port_changed(self, p):
        mcu = self.mcu
        if mcu is None or not hasattr(mcu, 'cpu'):
            return
        if p == 'D':
            latch, ddr = mcu.port_value('D')
            d = (latch & ddr) | (~ddr & 0xFF)
            prev = self.prev_d
            self.prev_d = d
            code = (d >> 3) & 7
            strobe = not (d & 0x40)
            if strobe and code == 5:
                if (prev & 0x01) and not (d & 0x01):          # AS falls
                    self.rtc.latch_address(mcu.port_value('A')[0])
                if not (prev & 0x04) and (d & 0x04):          # WR rises
                    self.rtc.write(mcu.time(), mcu.port_value('A')[0])
            if not (prev & 0x40) and (d & 0x40):              # strobe ends
                pcode = (prev >> 3) & 7
                a_latch, a_ddr = mcu.port_value('A')
                if a_ddr == 0xFF and pcode in (0, 1, 3):
                    if pcode == 3:
                        sel = mcu.port_value('B')[0] & 0x0F
                        if sel <= 5:
                            self._latch(f'PANEL{sel}', a_latch)
                    else:
                        self._latch(f'OUT{pcode}', a_latch)
        elif p == 'C':
            latch, ddr = mcu.port_value('C')
            sda_m = (latch >> 4) & 1 if ddr & 0x10 else 1
            scl = (latch >> 5) & 1 if ddr & 0x20 else 1
            self.see.update(scl, sda_m)
        if self.watch:
            self.check_watches(p)
            if p == 'H':
                lvl = self.pin_out('H', 1)
                if not self.heater_history or self.heater_history[-1][1] != lvl:
                    self.heater_history.append((mcu.time(), lvl))

    def _latch(self, name, v):
        if self.latches.get(name) != v:
            old = self.latches.get(name)
            self.latches[name] = v
            o = '--' if old is None else f'{old:08b}'
            self.log(self.mcu.time(), 'latch', f'{name}: {o} -> {v:08b}')

    def on_reset(self, cause):
        self.panel_ptr = 0

    # ------------------------------------------------------------- state
    def save_state(self, path):
        st = {
            'eeprom_0800': bytes(self.mcu.mem[0x0800:0x0A00]).hex(),
            'rtc': self.rtc.to_json(),
            'serial_eeprom': self.see.to_json(),
            'emulated_seconds': self.mcu.time(),
        }
        with open(path, 'w') as f:
            json.dump(st, f, indent=1)

    def load_state(self, path):
        with open(path) as f:
            st = json.load(f)
        self.mcu.mem[0x0800:0x0A00] = bytes.fromhex(st['eeprom_0800'])
        self.rtc.from_json(st['rtc'])
        self.see.from_json(st['serial_eeprom'])

    # --------------------------------------------------------- inspection
    def ram(self, a, n=1):
        return bytes(self.mcu.mem[a:a + n])

    def summary(self):
        m = self.mcu
        return '\n'.join([
            f'emulated time {m.time():.3f} s, {m.cpu.insn_count:,} instructions, '
            f'{m.reset_count} reset(s), bus {m.bus_hz() / 1e6:.4f} MHz',
            f'CPU: {m.cpu.regs_str()}{"  (WAIT)" if m.cpu.waiting else ""}',
            f'heater enable PTH1 = {self.pin_out("H", 1)}',
            f'clock chip: {self.rtc.time_str()}',
            'latches: ' + ', '.join(f'{k}={v:02X}' for k, v in sorted(self.latches.items())),
        ])


class Board1(BaseBoard):
    """MC68HC908AZ60A. Flash image optional."""
    name = 'board1'

    def __init__(self, flash=None, xtal_hz=4_915_200, verbose=True,
                 quiet_kinds=()):
        super().__init__(verbose, quiet_kinds)
        self.mcu = AZ('AZ60A', self, xtal_hz)
        if flash is not None:
            self.load_flash(flash)

    def load_flash(self, data):
        """Accepts a 32 KB image for $8000-$FFFF or a 64 KB full map."""
        if len(data) == 0x8000:
            self.mcu.load(0x8000, data)
        elif len(data) == 0x10000:
            for lo, hi in ((0x0450, 0x0500), (0x0580, 0x0600), (0x0E00, 0x10000)):
                self.mcu.load(lo, data[lo:hi])
            self.mcu.load(0x0600, data[0x0600:0x0A00])   # EEPROM-2 and -1
        else:
            raise ValueError('flash image must be 32 KB ($8000-$FFFF) or 64 KB')

    def power_on(self):
        vec = (self.mcu.mem[0xFFFE] << 8) | self.mcu.mem[0xFFFF]
        self.log(0.0, 'power', f'board 1 power-on, reset vector ${vec:04X}')
        if vec == 0xFFFF:
            self.log(0.0, 'note', 'flash is blank (no image loaded): the CPU will '
                     'fetch $FF opcodes and run off into the weeds')
        self.mcu.power_on()

    def port_changed(self, p):
        if self.watch and self.mcu is not None and hasattr(self.mcu, 'cpu'):
            self.check_watches(p)

    def summary(self):
        m = self.mcu
        return (f'emulated time {m.time():.3f} s, {m.cpu.insn_count:,} instructions, '
                f'{m.reset_count} reset(s)\nCPU: {m.cpu.regs_str()}')

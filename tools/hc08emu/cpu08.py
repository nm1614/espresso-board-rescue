# SPDX-License-Identifier: GPL-3.0-or-later
"""
cpu08.py - Motorola/Freescale CPU08 (68HC08) instruction-set core.

Covers the full HC08 instruction set (not the S08 additions), with the bus
cycle counts from the CPU08 Reference Manual. Memory and interrupts are
supplied by a "bus" object (see mcu_az.py):

    bus.read(addr) -> int        bus.write(addr, value)
    bus.pending_vector() -> int | None   (highest-priority enabled, unmasked)
    bus.irq_pin() -> 0/1         (for BIL/BIH)
    bus.illegal(kind, addr)      (illegal opcode -> MCU reset)

Registers: A, X, H (H:X index), SP, PC, CCR = V 1 1 H I N Z C.
"""


class CPU08:
    __slots__ = ('bus', 'a', 'x', 'h', 'sp', 'pc', 'v', 'hf', 'i', 'n', 'z',
                 'c', 'waiting', 'stopped', 'irq_inhibit', 'ops', 'ops9e',
                 'last_pc', 'insn_count', 'mem')

    def __init__(self, bus):
        self.bus = bus
        self.mem = bus.mem       # opcode/operand fetches bypass the I/O hooks
        self.ops = [None] * 256
        self.ops9e = [None] * 256
        self._build()
        self.reset_regs()

    # ------------------------------------------------------------ state
    def reset_regs(self):
        self.a = 0
        self.x = 0
        self.h = 0
        self.sp = 0x00FF
        self.v = self.hf = self.n = self.z = self.c = 0
        self.i = 1
        self.waiting = False
        self.stopped = False
        self.irq_inhibit = False
        self.insn_count = 0
        self.pc = (self.bus.read(0xFFFE) << 8) | self.bus.read(0xFFFF)
        self.last_pc = self.pc

    @property
    def ccr(self):
        return (self.v << 7) | 0x60 | (self.hf << 4) | (self.i << 3) | \
            (self.n << 2) | (self.z << 1) | self.c

    @ccr.setter
    def ccr(self, val):
        self.v = (val >> 7) & 1
        self.hf = (val >> 4) & 1
        self.i = (val >> 3) & 1
        self.n = (val >> 2) & 1
        self.z = (val >> 1) & 1
        self.c = val & 1

    @property
    def hx(self):
        return (self.h << 8) | self.x

    def set_hx(self, v):
        v &= 0xFFFF
        self.h = v >> 8
        self.x = v & 0xFF

    def regs_str(self):
        f = ''.join(ch if bit else '.' for ch, bit in
                    zip('VHINZC', (self.v, self.hf, self.i, self.n, self.z, self.c)))
        return (f'PC={self.pc:04X} A={self.a:02X} H:X={self.h:02X}{self.x:02X} '
                f'SP={self.sp:04X} CCR={f}')

    # ------------------------------------------------------------ helpers
    def fetch(self):
        pc = self.pc
        self.pc = (pc + 1) & 0xFFFF
        return self.mem[pc]

    def fetch16(self):
        pc = self.pc
        mem = self.mem
        self.pc = (pc + 2) & 0xFFFF
        return (mem[pc] << 8) | mem[(pc + 1) & 0xFFFF]

    def push(self, v):
        self.bus.write(self.sp, v & 0xFF)
        self.sp = (self.sp - 1) & 0xFFFF

    def pull(self):
        self.sp = (self.sp + 1) & 0xFFFF
        return self.bus.read(self.sp)

    def rel(self):
        off = self.fetch()
        return (self.pc + (off - 256 if off & 0x80 else off)) & 0xFFFF

    def nz(self, r):
        self.n = r >> 7
        self.z = 1 if r == 0 else 0

    # ------------------------------------------------------------ exec
    def interrupt(self, vector):
        """Stack the CPU state and jump through `vector` (9 cycles)."""
        self.push(self.pc & 0xFF)
        self.push(self.pc >> 8)
        self.push(self.x)
        self.push(self.a)
        self.push(self.ccr)
        self.i = 1
        self.waiting = False
        self.stopped = False
        self.pc = (self.bus.read(vector) << 8) | self.bus.read(vector + 1)
        return 9

    def step(self):
        """Execute one instruction (or take one interrupt). Returns bus cycles.
        While in WAIT/STOP returns 0 and does nothing; the MCU fast-forwards."""
        if self.irq_inhibit:          # the instruction after CLI/TAP runs first
            self.irq_inhibit = False
        elif not self.i:
            vec = self.bus.pending_vector()
            if vec is not None:
                return self.interrupt(vec)
        if self.waiting or self.stopped:
            return 0
        self.last_pc = self.pc
        self.insn_count += 1
        op = self.fetch()
        if op == 0x9E:
            op2 = self.fetch()
            fn = self.ops9e[op2]
            if fn is None:
                self.bus.illegal('opcode', self.last_pc)
                return 1
            return fn()
        fn = self.ops[op]
        if fn is None:
            self.bus.illegal('opcode', self.last_pc)
            return 1
        return fn()

    # ------------------------------------------------------------ table
    def _build(self):
        ops, ops9e = self.ops, self.ops9e
        rd, wr = self.bus.read, self.bus.write

        # ---- addressing-mode effective-address functions
        def ea_dir():
            return self.fetch()

        def ea_ext():
            return self.fetch16()

        def ea_ix2():
            return (self.fetch16() + ((self.h << 8) | self.x)) & 0xFFFF

        def ea_ix1():
            return (self.fetch() + ((self.h << 8) | self.x)) & 0xFFFF

        def ea_ix():
            return (self.h << 8) | self.x

        def ea_sp2():
            return (self.fetch16() + self.sp) & 0xFFFF

        def ea_sp1():
            return (self.fetch() + self.sp) & 0xFFFF

        # ---- bit manipulation: BRSET/BRCLR/BSET/BCLR
        for n in range(8):
            mask = 1 << n

            def brset(mask=mask, n=n):
                a = self.fetch()
                v = rd(a)
                t = self.rel()
                self.c = (v >> n) & 1
                if v & mask:
                    self.pc = t
                return 5

            def brclr(mask=mask, n=n):
                a = self.fetch()
                v = rd(a)
                t = self.rel()
                self.c = (v >> n) & 1
                if not v & mask:
                    self.pc = t
                return 5

            def bset(mask=mask):
                a = self.fetch()
                wr(a, rd(a) | mask)
                return 4

            def bclr(mask=mask):
                a = self.fetch()
                wr(a, rd(a) & ~mask & 0xFF)
                return 4

            ops[0x00 + 2 * n] = brset
            ops[0x01 + 2 * n] = brclr
            ops[0x10 + 2 * n] = bset
            ops[0x11 + 2 * n] = bclr

        # ---- branches
        def mk_branch(cond, cyc=3):
            def f():
                t = self.rel()
                if cond():
                    self.pc = t
                return cyc
            return f

        branches = {
            0x20: lambda: True,
            0x21: lambda: False,
            0x22: lambda: not (self.c | self.z),
            0x23: lambda: bool(self.c | self.z),
            0x24: lambda: not self.c,
            0x25: lambda: bool(self.c),
            0x26: lambda: not self.z,
            0x27: lambda: bool(self.z),
            0x28: lambda: not self.hf,
            0x29: lambda: bool(self.hf),
            0x2A: lambda: not self.n,
            0x2B: lambda: bool(self.n),
            0x2C: lambda: not self.i,
            0x2D: lambda: bool(self.i),
            0x2E: lambda: self.bus.irq_pin() == 0,
            0x2F: lambda: self.bus.irq_pin() == 1,
            0x90: lambda: not (self.n ^ self.v),
            0x91: lambda: bool(self.n ^ self.v),
            0x92: lambda: not (self.z | (self.n ^ self.v)),
            0x93: lambda: bool(self.z | (self.n ^ self.v)),
        }
        for op, cond in branches.items():
            ops[op] = mk_branch(cond)

        # ---- read-modify-write unary ops (NEG COM LSR ROR ASR LSL ROL DEC INC TST CLR)
        def u_neg(m):
            r = (-m) & 0xFF
            self.v = 1 if r == 0x80 else 0
            self.c = 1 if r else 0
            self.nz(r)
            return r

        def u_com(m):
            r = (~m) & 0xFF
            self.v = 0
            self.c = 1
            self.nz(r)
            return r

        def u_lsr(m):
            self.c = m & 1
            r = m >> 1
            self.nz(r)
            self.v = self.n ^ self.c
            return r

        def u_ror(m):
            r = (m >> 1) | (self.c << 7)
            self.c = m & 1
            self.nz(r)
            self.v = self.n ^ self.c
            return r

        def u_asr(m):
            r = (m >> 1) | (m & 0x80)
            self.c = m & 1
            self.nz(r)
            self.v = self.n ^ self.c
            return r

        def u_lsl(m):
            r = (m << 1) & 0xFF
            self.c = m >> 7
            self.nz(r)
            self.v = self.n ^ self.c
            return r

        def u_rol(m):
            r = ((m << 1) | self.c) & 0xFF
            self.c = m >> 7
            self.nz(r)
            self.v = self.n ^ self.c
            return r

        def u_dec(m):
            r = (m - 1) & 0xFF
            self.v = 1 if r == 0x7F else 0
            self.nz(r)
            return r

        def u_inc(m):
            r = (m + 1) & 0xFF
            self.v = 1 if r == 0x80 else 0
            self.nz(r)
            return r

        def u_tst(m):
            self.v = 0
            self.nz(m)
            return None

        def u_clr(m):
            self.v = 0
            self.n = 0
            self.z = 1
            return 0

        unary = {0x0: u_neg, 0x3: u_com, 0x4: u_lsr, 0x6: u_ror, 0x7: u_asr,
                 0x8: u_lsl, 0x9: u_rol, 0xA: u_dec, 0xC: u_inc, 0xD: u_tst,
                 0xF: u_clr}

        def mk_rmw_mem(fn, ea, cyc, tst_cyc):
            is_tst = fn is u_tst

            def f():
                a = ea()
                r = fn(rd(a))
                if r is not None:
                    wr(a, r)
                return tst_cyc if is_tst else cyc
            return f

        def mk_rmw_a(fn):
            def f():
                r = fn(self.a)
                if r is not None:
                    self.a = r
                return 1
            return f

        def mk_rmw_x(fn):
            def f():
                r = fn(self.x)
                if r is not None:
                    self.x = r
                return 1
            return f

        for col, fn in unary.items():
            ops[0x30 | col] = mk_rmw_mem(fn, ea_dir, 4, 3)
            ops[0x40 | col] = mk_rmw_a(fn)
            ops[0x50 | col] = mk_rmw_x(fn)
            ops[0x60 | col] = mk_rmw_mem(fn, ea_ix1, 4, 3)
            ops[0x70 | col] = mk_rmw_mem(fn, ea_ix, 3, 2)
            ops9e[0x60 | col] = mk_rmw_mem(fn, ea_sp1, 5, 4)

        # ---- CBEQ / DBNZ
        def cbeq_mem(ea, cyc, postinc=False):
            def f():
                a = ea()
                m = rd(a)
                t = self.rel()
                if postinc:
                    self.set_hx(((self.h << 8) | self.x) + 1)
                if self.a == m:
                    self.pc = t
                return cyc
            return f

        ops[0x31] = cbeq_mem(ea_dir, 5)
        ops[0x61] = cbeq_mem(ea_ix1, 5, postinc=True)
        ops[0x71] = cbeq_mem(ea_ix, 4, postinc=True)
        ops9e[0x61] = cbeq_mem(ea_sp1, 6)

        def cbeqa():
            m = self.fetch()
            t = self.rel()
            if self.a == m:
                self.pc = t
            return 4

        def cbeqx():
            m = self.fetch()
            t = self.rel()
            if self.x == m:
                self.pc = t
            return 4

        ops[0x41] = cbeqa
        ops[0x51] = cbeqx

        def dbnz_mem(ea, cyc):
            def f():
                a = ea()
                r = (rd(a) - 1) & 0xFF
                wr(a, r)
                t = self.rel()
                if r:
                    self.pc = t
                return cyc
            return f

        ops[0x3B] = dbnz_mem(ea_dir, 5)
        ops[0x6B] = dbnz_mem(ea_ix1, 5)
        ops[0x7B] = dbnz_mem(ea_ix, 4)
        ops9e[0x6B] = dbnz_mem(ea_sp1, 6)

        def dbnza():
            self.a = (self.a - 1) & 0xFF
            t = self.rel()
            if self.a:
                self.pc = t
            return 3

        def dbnzx():
            self.x = (self.x - 1) & 0xFF
            t = self.rel()
            if self.x:
                self.pc = t
            return 3

        ops[0x4B] = dbnza
        ops[0x5B] = dbnzx

        # ---- MUL, DIV, NSA, DAA
        def mul():
            r = self.x * self.a
            self.x = r >> 8
            self.a = r & 0xFF
            self.hf = 0
            self.c = 0
            return 5

        def div():
            dividend = (self.h << 8) | self.a
            if self.x == 0 or dividend // self.x > 0xFF:
                self.c = 1  # result registers are indeterminate; leave them
            else:
                q, r = divmod(dividend, self.x)
                self.a = q
                self.h = r
                self.c = 0
                self.z = 1 if q == 0 else 0
            return 7

        def nsa():
            self.a = ((self.a << 4) | (self.a >> 4)) & 0xFF
            return 3

        def daa():
            a = self.a
            corr = 0
            c = 0
            if self.hf or (a & 0x0F) > 9:
                corr |= 0x06
            if self.c or a > 0x99:
                corr |= 0x60
                c = 1
            r = (a + corr) & 0xFF
            self.c = c
            self.nz(r)
            self.a = r
            return 2

        ops[0x42] = mul
        ops[0x52] = div
        ops[0x62] = nsa
        ops[0x72] = daa

        # ---- 16-bit H:X ops
        def ldhx_imm():
            v = self.fetch16()
            self.set_hx(v)
            self.v = 0
            self.n = v >> 15
            self.z = 1 if v == 0 else 0
            return 3

        def ldhx_dir():
            a = self.fetch()
            v = (rd(a) << 8) | rd((a + 1) & 0xFFFF)
            self.set_hx(v)
            self.v = 0
            self.n = v >> 15
            self.z = 1 if v == 0 else 0
            return 4

        def sthx_dir():
            a = self.fetch()
            wr(a, self.h)
            wr((a + 1) & 0xFFFF, self.x)
            v = (self.h << 8) | self.x
            self.v = 0
            self.n = v >> 15
            self.z = 1 if v == 0 else 0
            return 4

        def cphx(m):
            hx = (self.h << 8) | self.x
            r = hx - m
            self.c = 1 if r < 0 else 0
            r &= 0xFFFF
            self.v = 1 if ((hx ^ m) & (hx ^ r) & 0x8000) else 0
            self.n = r >> 15
            self.z = 1 if r == 0 else 0

        def cphx_imm():
            cphx(self.fetch16())
            return 3

        def cphx_dir():
            a = self.fetch()
            cphx((rd(a) << 8) | rd((a + 1) & 0xFFFF))
            return 4

        ops[0x45] = ldhx_imm
        ops[0x55] = ldhx_dir
        ops[0x35] = sthx_dir
        ops[0x65] = cphx_imm
        ops[0x75] = cphx_dir

        # ---- MOV
        def mov_flags(v):
            self.v = 0
            self.nz(v)

        def mov_dd():
            s = self.fetch()
            d = self.fetch()
            v = rd(s)
            wr(d, v)
            mov_flags(v)
            return 5

        def mov_d_xp():
            s = self.fetch()
            v = rd(s)
            wr((self.h << 8) | self.x, v)
            self.set_hx(((self.h << 8) | self.x) + 1)
            mov_flags(v)
            return 4

        def mov_imm_d():
            v = self.fetch()
            d = self.fetch()
            wr(d, v)
            mov_flags(v)
            return 4

        def mov_xp_d():
            d = self.fetch()
            v = rd((self.h << 8) | self.x)
            wr(d, v)
            self.set_hx(((self.h << 8) | self.x) + 1)
            mov_flags(v)
            return 4

        ops[0x4E] = mov_dd
        ops[0x5E] = mov_d_xp
        ops[0x6E] = mov_imm_d
        ops[0x7E] = mov_xp_d

        # ---- inherent / control (row 8 and 9)
        def rti():
            self.ccr = self.pull()
            self.a = self.pull()
            self.x = self.pull()
            hi = self.pull()
            self.pc = (hi << 8) | self.pull()
            self.irq_inhibit = False
            return 7

        def rts():
            hi = self.pull()
            self.pc = (hi << 8) | self.pull()
            return 4

        def swi():
            self.interrupt(0xFFFC)
            return 9

        def tap():
            self.ccr = self.a
            self.irq_inhibit = True
            return 2

        def tpa():
            self.a = self.ccr
            return 1

        def pula():
            self.a = self.pull()
            return 2

        def psha():
            self.push(self.a)
            return 2

        def pulx():
            self.x = self.pull()
            return 2

        def pshx():
            self.push(self.x)
            return 2

        def pulh():
            self.h = self.pull()
            return 2

        def pshh():
            self.push(self.h)
            return 2

        def clrh():
            self.h = 0
            return 1

        def stop():
            self.i = 0
            if self.bus.stop_allowed():
                self.stopped = True
            else:
                self.bus.illegal('opcode', self.last_pc)
            return 1

        def wait():
            self.i = 0
            self.waiting = True
            return 1

        def txs():
            self.sp = (((self.h << 8) | self.x) - 1) & 0xFFFF
            return 2

        def tsx():
            self.set_hx(self.sp + 1)
            return 2

        def tax():
            self.x = self.a
            return 1

        def txa():
            self.a = self.x
            return 1

        def clc():
            self.c = 0
            return 1

        def sec():
            self.c = 1
            return 1

        def cli():
            self.i = 0
            self.irq_inhibit = True
            return 2

        def sei():
            self.i = 1
            return 2

        def rsp():
            self.sp = (self.sp & 0xFF00) | 0xFF
            return 1

        def nop():
            return 1

        for op, fn in {0x80: rti, 0x81: rts, 0x83: swi, 0x84: tap, 0x85: tpa,
                       0x86: pula, 0x87: psha, 0x88: pulx, 0x89: pshx,
                       0x8A: pulh, 0x8B: pshh, 0x8C: clrh, 0x8E: stop,
                       0x8F: wait, 0x94: txs, 0x95: tsx, 0x97: tax, 0x98: clc,
                       0x99: sec, 0x9A: cli, 0x9B: sei, 0x9C: rsp, 0x9D: nop,
                       0x9F: txa}.items():
            ops[op] = fn

        # ---- register/memory ALU (rows A-F, 9ED, 9EE)
        def add(m, carry):
            a = self.a
            r = a + m + carry
            self.hf = 1 if ((a & 0xF) + (m & 0xF) + carry) > 0xF else 0
            self.c = 1 if r > 0xFF else 0
            r &= 0xFF
            self.v = 1 if (~(a ^ m) & (a ^ r) & 0x80) else 0
            self.nz(r)
            return r

        def sub(reg, m, borrow):
            r = reg - m - borrow
            self.c = 1 if r < 0 else 0
            r &= 0xFF
            self.v = 1 if ((reg ^ m) & (reg ^ r) & 0x80) else 0
            self.nz(r)
            return r

        def logic(r):
            self.v = 0
            self.nz(r)
            return r

        def a_sub(m):
            self.a = sub(self.a, m, 0)

        def a_cmp(m):
            sub(self.a, m, 0)

        def a_sbc(m):
            self.a = sub(self.a, m, self.c)

        def a_cpx(m):
            sub(self.x, m, 0)

        def a_and(m):
            self.a = logic(self.a & m)

        def a_bit(m):
            logic(self.a & m)

        def a_lda(m):
            self.a = logic(m)

        def a_eor(m):
            self.a = logic(self.a ^ m)

        def a_adc(m):
            self.a = add(m, self.c)

        def a_ora(m):
            self.a = logic(self.a | m)

        def a_add(m):
            self.a = add(m, 0)

        def a_ldx(m):
            self.x = logic(m)

        readers = {0x0: a_sub, 0x1: a_cmp, 0x2: a_sbc, 0x3: a_cpx, 0x4: a_and,
                   0x5: a_bit, 0x6: a_lda, 0x8: a_eor, 0x9: a_adc, 0xA: a_ora,
                   0xB: a_add, 0xE: a_ldx}

        def mk_imm(fn):
            def f():
                fn(self.fetch())
                return 2
            return f

        def mk_rd(fn, ea, cyc):
            def f():
                fn(rd(ea()))
                return cyc
            return f

        def mk_sta(ea, cyc):
            def f():
                wr(ea(), self.a)
                logic(self.a)
                return cyc
            return f

        def mk_stx(ea, cyc):
            def f():
                wr(ea(), self.x)
                logic(self.x)
                return cyc
            return f

        def mk_jmp(ea, cyc):
            def f():
                self.pc = ea()
                return cyc
            return f

        def mk_jsr(ea, cyc):
            def f():
                t = ea()
                self.push(self.pc & 0xFF)
                self.push(self.pc >> 8)
                self.pc = t
                return cyc
            return f

        # mode table: (row, ea, read/store cycles, jmp cycles, jsr cycles)
        modes = [
            (0xB0, ea_dir, 3, 2, 4, ops),
            (0xC0, ea_ext, 4, 3, 5, ops),
            (0xD0, ea_ix2, 4, 4, 6, ops),
            (0xE0, ea_ix1, 3, 3, 5, ops),
            (0xF0, ea_ix, 2, 2, 4, ops),
            (0xD0, ea_sp2, 5, None, None, ops9e),
            (0xE0, ea_sp1, 4, None, None, ops9e),
        ]
        for col, fn in readers.items():
            ops[0xA0 | col] = mk_imm(fn)
        for row, ea, cyc, jcyc, scyc, table in modes:
            for col, fn in readers.items():
                table[row | col] = mk_rd(fn, ea, cyc)
            table[row | 0x7] = mk_sta(ea, cyc)
            table[row | 0xF] = mk_stx(ea, cyc)
            if jcyc is not None:
                table[row | 0xC] = mk_jmp(ea, jcyc)
                table[row | 0xD] = mk_jsr(ea, scyc)

        def ais():
            off = self.fetch()
            self.sp = (self.sp + (off - 256 if off & 0x80 else off)) & 0xFFFF
            return 2

        def aix():
            off = self.fetch()
            self.set_hx(((self.h << 8) | self.x) + (off - 256 if off & 0x80 else off))
            return 2

        def bsr():
            t = self.rel()
            self.push(self.pc & 0xFF)
            self.push(self.pc >> 8)
            self.pc = t
            return 4

        ops[0xA7] = ais
        ops[0xAF] = aix
        ops[0xAD] = bsr


# Instruction lengths, for the disassembly cross-check and the tracer.
def insn_length(op, op2=None):
    """Length in bytes of the instruction starting with `op` (and op2 after a
    $9E prefix). Returns None for an illegal opcode."""
    if op == 0x9E:
        if op2 is None:
            return None
        hi, lo = op2 >> 4, op2 & 0xF
        if hi == 0x6:
            if lo in (0x2, 0x5, 0xE):
                return None
            return 4 if lo in (0x1, 0xB) else 3
        if hi == 0xD and lo not in (0xC, 0xD):
            return 4
        if hi == 0xE and lo not in (0xC, 0xD):
            return 3
        return None
    hi, lo = op >> 4, op & 0xF
    if hi == 0x0:
        return 3
    if hi in (0x1, 0x2):
        return 2
    if hi == 0x3:
        if lo in (0x2, 0xE):
            return None
        return 3 if lo in (0x1, 0xB) else 2
    if hi in (0x4, 0x5):
        if (op == 0x45) or (op == 0x4E):
            return 3
        if op in (0x41, 0x51, 0x55, 0x5E):
            return 3 if op in (0x41, 0x51) else 2
        if op in (0x4B, 0x5B):
            return 2
        return 1
    if hi == 0x6:
        if op == 0x65:
            return 3
        if op == 0x6E:
            return 3
        if op == 0x62:
            return 1
        return 3 if lo in (0x1, 0xB) else 2
    if hi == 0x7:
        if op in (0x75, 0x7E, 0x71, 0x7B):
            return 2
        if op == 0x72:
            return 1
        return 1
    if hi == 0x8:
        return None if lo in (0x2, 0xD) else 1
    if hi == 0x9:
        if lo <= 3:
            return 2
        return None if lo == 0x6 else 1
    if hi == 0xA:
        return None if lo == 0xC else 2
    if hi == 0xB:
        return 2
    if hi == 0xC:
        return 3
    if hi == 0xD:
        return 3
    if hi == 0xE:
        return 2
    return 1  # 0xF_

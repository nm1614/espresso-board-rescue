#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for the CPU model.  Run:  python tools/hc08emu/test_cpu.py"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from hc08emu import insn_length                  # noqa: E402
from hc08emu.cpu08 import CPU08                  # noqa: E402


class FlatBus:
    """64 KB RAM bus for CPU unit tests."""

    def __init__(self, code, org=0x8000):
        self.m = self.mem = bytearray(0x10000)
        self.m[org:org + len(code)] = code
        self.m[0xFFFE], self.m[0xFFFF] = org >> 8, org & 0xFF
        self.irq = 1

    def read(self, a):
        return self.m[a]

    def write(self, a, v):
        self.m[a] = v & 0xFF

    def pending_vector(self):
        return None

    def irq_pin(self):
        return self.irq

    def illegal(self, kind, a):
        raise AssertionError(f'illegal {kind} at {a:04X}')

    def stop_allowed(self):
        return True


def run(code, steps=None, setup=None):
    bus = FlatBus(bytes(code))
    cpu = CPU08(bus)
    if setup:
        setup(cpu, bus)
    n = 0
    while cpu.pc < 0x8000 + len(code) and (steps is None or n < steps):
        cpu.step()
        n += 1
    return cpu, bus


class TestOpcodes(unittest.TestCase):
    def test_every_legal_opcode_has_handler(self):
        cpu = CPU08(FlatBus(b'\x9d'))
        for op in range(256):
            if op == 0x9E:
                for op2 in range(256):
                    legal = insn_length(0x9E, op2) is not None
                    self.assertEqual(legal, cpu.ops9e[op2] is not None, f'9E {op2:02X}')
                continue
            legal = insn_length(op) is not None
            self.assertEqual(legal, cpu.ops[op] is not None, f'{op:02X}')


class TestCPU(unittest.TestCase):
    def test_add_flags(self):
        cpu, _ = run([0xA6, 0x7F, 0xAB, 0x01])          # lda #$7F; add #1
        self.assertEqual(cpu.a, 0x80)
        self.assertEqual((cpu.v, cpu.n, cpu.z, cpu.c, cpu.hf), (1, 1, 0, 0, 1))
        cpu, _ = run([0xA6, 0xFF, 0xAB, 0x01])
        self.assertEqual((cpu.a, cpu.z, cpu.c, cpu.v), (0, 1, 1, 0))

    def test_sub_cmp_sbc(self):
        cpu, _ = run([0xA6, 0x10, 0xA0, 0x20])           # 10 - 20
        self.assertEqual((cpu.a, cpu.c, cpu.n, cpu.v), (0xF0, 1, 1, 0))
        cpu, _ = run([0xA6, 0x80, 0xA1, 0x01])           # cmp: 80-01 -> V
        self.assertEqual((cpu.a, cpu.v, cpu.c), (0x80, 1, 0))
        cpu, _ = run([0x99, 0xA6, 0x05, 0xA2, 0x03])     # sec; 5-3-1
        self.assertEqual(cpu.a, 1)

    def test_daa(self):
        cpu, _ = run([0xA6, 0x19, 0xAB, 0x28, 0x72])     # 19 + 28 = 47 BCD
        self.assertEqual((cpu.a, cpu.c), (0x47, 0))
        cpu, _ = run([0xA6, 0x99, 0xAB, 0x01, 0x72])     # 99 + 1 = 00 C=1
        self.assertEqual((cpu.a, cpu.c), (0x00, 1))

    def test_mul_div(self):
        cpu, _ = run([0xA6, 0x12, 0xAE, 0x34, 0x42])     # 12*34 = 03A8
        self.assertEqual((cpu.x, cpu.a, cpu.c), (0x03, 0xA8, 0))
        # H:A = 0x0123 / X=0x10 -> A=0x12 rem H=0x03
        cpu, _ = run([0x45, 0x01, 0x10, 0xA6, 0x23, 0x52])
        self.assertEqual((cpu.a, cpu.h, cpu.c), (0x12, 0x03, 0))
        cpu, _ = run([0x45, 0x10, 0x00, 0xA6, 0x00, 0x52])   # X=0 -> C
        self.assertEqual(cpu.c, 1)

    def test_hx_ops(self):
        cpu, _ = run([0x45, 0x12, 0x34, 0xAF, 0xFE, 0x65, 0x12, 0x32])
        self.assertEqual(cpu.hx, 0x1232)
        self.assertEqual(cpu.z, 1)
        cpu, bus = run([0x45, 0xAB, 0xCD, 0x35, 0x60, 0x45, 0, 0, 0x55, 0x60])
        self.assertEqual((bus.m[0x60], bus.m[0x61], cpu.hx), (0xAB, 0xCD, 0xABCD))
        self.assertEqual(cpu.n, 1)

    def test_shifts(self):
        cpu, _ = run([0xA6, 0x81, 0x44])                 # lsra
        self.assertEqual((cpu.a, cpu.c, cpu.n, cpu.v), (0x40, 1, 0, 1))
        cpu, _ = run([0x98, 0xA6, 0x81, 0x46])           # clc; rora
        self.assertEqual((cpu.a, cpu.c), (0x40, 1))
        cpu, _ = run([0xA6, 0x81, 0x47])                 # asra
        self.assertEqual((cpu.a, cpu.c), (0xC0, 1))
        cpu, _ = run([0xA6, 0x80, 0x40])                 # nega -> V
        self.assertEqual((cpu.a, cpu.v, cpu.c), (0x80, 1, 1))

    def test_branches_signed(self):
        # lda #$80; cmp #$01 -> N=0 V=1: BLT taken (-128 < 1)
        cpu, _ = run([0xA6, 0x80, 0xA1, 0x01, 0x91, 0x02, 0xA6, 0x00, 0x9D])
        self.assertEqual(cpu.a, 0x80)

    def test_brset_carry_and_bset(self):
        cpu, bus = run([0x14, 0x70, 0x04, 0x70, 0x00])   # bset 2,$70; brset 2,$70,+0
        self.assertEqual((bus.m[0x70], cpu.c), (0x04, 1))

    def test_cbeq_mov_postinc(self):
        def setup(cpu, bus):
            bus.m[0x200] = 0x55
            bus.m[0x50] = 0x77
        cpu, bus = run([0x45, 0x02, 0x00, 0xA6, 0x55, 0x71, 0x00,
                        0x45, 0x03, 0x00, 0x5E, 0x50], setup=setup)
        self.assertEqual(bus.m[0x300], 0x77)
        self.assertEqual(cpu.hx, 0x0301)

    def test_stack_jsr_rts_and_interrupt_frame(self):
        # sp=$044F; jsr $8008; ... $8008: rts
        code = [0x45, 0x04, 0x50, 0x94, 0xCD, 0x80, 0x08, 0x9D, 0x81]
        cpu, bus = run(code, steps=4)                    # ldhx, txs, jsr, rts
        self.assertEqual(cpu.pc, 0x8007)
        self.assertEqual(cpu.sp, 0x044F)
        bus.m[0xFFF6], bus.m[0xFFF7] = 0x90, 0x00
        cpu.a, cpu.x = 0x11, 0x22
        ccr_before = cpu.ccr
        cpu.interrupt(0xFFF6)
        self.assertEqual(cpu.pc, 0x9000)
        self.assertEqual(cpu.sp, 0x044A)
        # frame from low to high address: CCR, A, X, PCH, PCL
        self.assertEqual(list(bus.m[0x044B:0x0450]),
                         [ccr_before, 0x11, 0x22, 0x80, 0x07])
        bus.m[0x9000] = 0x80                             # rti
        cpu.step()
        self.assertEqual((cpu.pc, cpu.sp, cpu.a, cpu.x), (0x8007, 0x044F, 0x11, 0x22))

    def test_wait_clears_i(self):
        cpu, _ = run([0x8F], steps=1)
        self.assertEqual((cpu.i, cpu.waiting), (0, True))


if __name__ == '__main__':
    unittest.main()

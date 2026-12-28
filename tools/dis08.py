#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""
dis08.py - recursive-descent disassembler for one 32 KB bank of a
68HC08 program image (the bank is mapped at CPU $8000-$FFFF).

Usage: python3 dis08.py <image.bin> <bank 0-3> <out.asm> [summary.md]

Needs Capstone >= 4 (M680X, 6808 mode). Starts from every vector in
$FFD0-$FFFE, follows branches/calls/jumps, and dumps everything it cannot
reach as data. Register names are only given for registers whose addresses are
well established for the HC08AZ family; everything else stays numeric.
"""
import re
import sys
from collections import defaultdict

import capstone as cs

BASE = 0x8000
VEC_LO, VEC_HI = 0xFFD0, 0xFFFE

# HC08AZ direct-page registers (only the well-established ones).
REGS = {
    0x00: 'PTA', 0x01: 'PTB', 0x02: 'PTC', 0x03: 'PTD',
    0x04: 'DDRA', 0x05: 'DDRB', 0x06: 'DDRC', 0x07: 'DDRD',
    0x08: 'PTE', 0x09: 'PTF', 0x0A: 'PTG', 0x0B: 'PTH',
    0x0C: 'DDRE', 0x0D: 'DDRF', 0x0E: 'DDRG', 0x0F: 'DDRH',
    0x10: 'SPCR', 0x11: 'SPSCR', 0x12: 'SPDR',
    0x13: 'SCC1', 0x14: 'SCC2', 0x15: 'SCC3', 0x16: 'SCS1',
    0x17: 'SCS2', 0x18: 'SCDR', 0x19: 'SCBR',
    0x1F: 'CONFIG1',
}
# Vector names: only reset/SWI/IRQ are certain; the rest are marked by address.
VEC_NAMES = {0xFFFE: 'RESET', 0xFFFC: 'SWI', 0xFFFA: 'IRQ'}

COND_BRANCH = {
    'bcc', 'bcs', 'beq', 'bne', 'bge', 'bgt', 'ble', 'blt', 'bhi', 'bls',
    'bhs', 'blo', 'bmi', 'bpl', 'bhcc', 'bhcs', 'bih', 'bil', 'bmc', 'bms',
    'brset', 'brclr', 'cbeq', 'cbeqa', 'cbeqx', 'dbnz', 'dbnza', 'dbnzx',
}
HEX = re.compile(r'\$([0-9a-fA-F]+)')


def last_hex(op_str):
    m = HEX.findall(op_str)
    return int(m[-1], 16) if m else None


WIDE_IMM = {'ldhx', 'cphx', 'aix', 'ais'}
DEC = re.compile(r'(#?)(-?\d+)(?![\dA-Fa-f])')


def normalize(mn, ops, size):
    """Capstone prints immediates and index offsets as signed decimal;
    rewrite them as $hex so addresses and labels show up."""
    if not ops:
        return ops

    def rep(m):
        imm, num = m.group(1), int(m.group(2))
        if imm:
            wide = mn in ('ldhx', 'cphx')
            if mn in ('aix', 'ais'):
                return f'#{num}'
            return f'#${num & (0xFFFF if wide else 0xFF):0{4 if wide else 2}X}'
        # bit numbers (bset/bclr/brset/brclr first operand) stay decimal
        return None

    out, pos = [], 0
    for m in DEC.finditer(ops):
        start = m.start()
        # skip parts that are already hex ($..) or bit indices
        if start > 0 and ops[start - 1] == '$':
            continue
        r = rep(m)
        if r is None:
            # indexed offset "N, x": 1 byte (IX1) or 2 bytes (IX2)
            tail = ops[m.end():].lstrip()
            if tail.startswith(', x') or tail.startswith(',x') or tail.startswith(', sp') or tail.startswith(',sp'):
                num = int(m.group(2))
                wide = size >= 3 and mn not in ('brset', 'brclr', 'cbeq', 'dbnz')
                r = f'${num & 0xFFFF:04X}' if wide else f'${num & 0xFF:02X}'
            else:
                continue
        out.append(ops[pos:start])
        out.append(r)
        pos = m.end()
    out.append(ops[pos:])
    return ''.join(out)


def main():
    path, bank, out_asm = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    out_sum = sys.argv[4] if len(sys.argv) > 4 else None
    data = open(path, 'rb').read()
    rom = data[bank * 0x8000:(bank + 1) * 0x8000]

    def in_rom(a):
        return BASE <= a <= 0xFFFF

    def word(a):
        o = a - BASE
        return (rom[o] << 8) | rom[o + 1]

    md = cs.Cs(cs.CS_ARCH_M680X, cs.CS_MODE_M680X_6808)
    md.detail = False

    insns = {}                       # addr -> (size, mnemonic, op_str, bytes)
    labels = {}                      # addr -> name
    callers = defaultdict(set)       # sub addr -> call sites
    xref_ext = defaultdict(lambda: defaultdict(set))  # ext addr -> mnem -> sites
    indirect = []                    # (addr, text) - unresolved only
    jump_tables = {}                 # table addr -> entry count
    recent = []                      # last few instructions on this path
    rom_imm = defaultdict(set)       # #$8xxx immediates (pointers into ROM)
    bad = []

    # Vector table
    vectors = {}
    for va in range(VEC_LO, VEC_HI + 1, 2):
        tgt = word(va)
        vectors[va] = tgt
    work = []
    seen_vec_targets = {}
    for va, tgt in sorted(vectors.items(), reverse=True):
        if in_rom(tgt):
            name = VEC_NAMES.get(va)
            if tgt in seen_vec_targets:
                continue
            seen_vec_targets[tgt] = va
            labels[tgt] = (name.lower() + '_handler') if name else 'vec%04X_handler' % va
            work.append(tgt)
    shared = [t for t in set(vectors.values()) if list(vectors.values()).count(t) > 1]
    for t in shared:
        if in_rom(t):
            labels[t] = 'default_irq_%04X' % t

    def resolve_jump_table(jmp_addr):
        """Pattern: lda TBL,x / psha / incx / ldx TBL,x / pulh / jmp ,x,
        optionally preceded by 'and #mask'. Returns (table, targets)."""
        tbl, mask = None, None
        for (ra, rmn, rops) in reversed(recent[-10:]):
            if rmn in ('lda', 'ldx') and tbl is None:
                m = re.match(r'\$([0-9A-F]{4}), x', rops)
                if m:
                    tbl = int(m.group(1), 16)
            if rmn == 'and' and mask is None:
                m = re.match(r'#\$([0-9A-F]{2})', rops)
                if m:
                    mask = int(m.group(1), 16)
        if tbl is None or not in_rom(tbl):
            return None, []
        if mask in (1, 3, 7, 15, 31, 63, 127):
            # index was masked then doubled (lsla): mask+1 entries
            count = mask + 1
        else:
            count = 0
            while count < 64 and in_rom(tbl + 2 * count + 1) and in_rom(word(tbl + 2 * count)):
                count += 1
        targets = [word(tbl + 2 * k) for k in range(count)]
        return tbl, [t for t in targets if in_rom(t)]

    while work:
        a = work.pop()
        recent = []
        while in_rom(a) and a not in insns:
            o = a - BASE
            chunk = rom[o:o + 5]
            got = list(md.disasm(chunk, a, count=1))
            if not got:
                bad.append(a)
                break
            i = got[0]
            mn = i.mnemonic.lower()
            # Capstone 4.0.2 swaps BSET/BCLR for the 6808. Real encoding:
            # $10+2n = BSET n, $11+2n = BCLR n (see CPU08 reference manual).
            if 0x10 <= rom[o] <= 0x1F and mn in ('bset', 'bclr'):
                mn = 'bset' if rom[o] % 2 == 0 else 'bclr'
            ops = normalize(mn, i.op_str, i.size)
            insns[a] = (i.size, mn, ops, bytes(i.bytes))
            recent.append((a, mn, ops))
            nxt = a + i.size

            # record data accesses outside ROM / immediates pointing into ROM
            if mn not in ('jsr', 'jmp', 'bsr', 'bra', 'brn') and mn not in COND_BRANCH:
                for h in HEX.findall(ops):
                    v = int(h, 16)
                    if '#' in ops and ops.strip().startswith('#'):
                        if in_rom(v) and len(h) >= 4:
                            rom_imm[v].add(a)
                        continue
                    if not in_rom(v) and v > 0x3F:
                        xref_ext[v][mn].add(a)

            # WAIT/STOP resume at the next instruction after the interrupt
            # handler returns, so they do not end the flow.
            if mn in ('rts', 'rti'):
                break
            if mn in ('jsr', 'bsr'):
                if ',' in ops or ops.strip().startswith('x') or ops.strip() == ',x':
                    indirect.append((a, f'{mn} {ops}'))
                else:
                    t = last_hex(ops)
                    if t is not None and in_rom(t):
                        callers[t].add(a)
                        labels.setdefault(t, 'sub_%04X' % t)
                        work.append(t)
                a = nxt
                continue
            if mn in ('jmp', 'bra'):
                if mn == 'jmp' and (',' in ops or 'x' in ops.lower().replace('0x', '')):
                    tbl, targets = resolve_jump_table(a)
                    if targets:
                        jump_tables[tbl] = len(targets)
                        labels.setdefault(tbl, 'jt_%04X' % tbl)
                        for k, t in enumerate(targets):
                            labels.setdefault(t, 'case_%04X' % t)
                            work.append(t)
                    else:
                        indirect.append((a, f'{mn} {ops}'))
                else:
                    t = last_hex(ops)
                    if t is not None and in_rom(t):
                        labels.setdefault(t, 'loc_%04X' % t)
                        work.append(t)
                break
            if mn in COND_BRANCH:
                t = last_hex(ops)
                if t is not None and in_rom(t):
                    labels.setdefault(t, 'loc_%04X' % t)
                    work.append(t)
            a = nxt

    # mark ROM pointers that land on data as table labels
    code_bytes = set()
    for a, (sz, *_rest) in insns.items():
        code_bytes.update(range(a, a + sz))
    for v in rom_imm:
        if v not in code_bytes:
            labels.setdefault(v, 'tbl_%04X' % v)

    def sub_ops(ops):
        def rep(m):
            imm, h = m.group(1), m.group(2)
            v = int(h, 16)
            if imm:                      # immediate value: never rename
                return m.group(0)
            if v in labels and in_rom(v):
                return labels[v]
            if len(h) <= 2 and v in REGS and not ops.rstrip().endswith(', x'):
                return REGS[v]
            return m.group(0)
        return re.sub(r'(#?)\$([0-9a-fA-F]+)', rep, ops)

    # ---- write listing ----
    out = []
    w = out.append
    w(f'; bank {bank} (file offset 0x{bank*0x8000:05X}), mapped at $8000-$FFFF')
    w('; generated by dis08.py (Capstone M680X/6808, recursive descent)')
    w('; register names: well-established HC08AZ ones only; others left numeric')
    w('')
    a = BASE
    while a <= 0xFFFF:
        if a in insns:
            if a in labels:
                w('')
                if a in callers:
                    cs_ = ', '.join('$%04X' % c for c in sorted(callers[a])[:8])
                    more = '' if len(callers[a]) <= 8 else f' (+{len(callers[a]) - 8} more)'
                    w(f'; called from {cs_}{more}')
                w(f'{labels[a]}:')
            sz, mn, ops, raw = insns[a]
            text = f'{mn:<6} {sub_ops(ops)}'.rstrip()
            w(f'    {text:<40} ; {a:04X}: {raw.hex(" ")}')
            a += sz
            continue
        if a in jump_tables:
            w('')
            w(f'{labels[a]}:                                  ; jump table, {jump_tables[a]} entries')
            for k in range(jump_tables[a]):
                t = word(a + 2 * k)
                w(f'    dw     {labels.get(t, "$%04X" % t):<33} ; {a+2*k:04X}: case {k}')
            a += 2 * jump_tables[a]
            continue
        # data run until next instruction or label
        start = a
        while a <= 0xFFFF and a not in insns and a not in jump_tables and (a == start or a not in labels):
            a += 1
        blob = rom[start - BASE:a - BASE]
        if start in labels:
            w('')
            w(f'{labels[start]}:')
        if start >= VEC_LO and start <= 0xFFFF:
            for va in range(start & ~1, a, 2):
                if VEC_LO <= va <= VEC_HI:
                    t = word(va)
                    nm = VEC_NAMES.get(va, f'vector ${va:04X}')
                    w(f'    dw     {labels.get(t, "$%04X" % t):<33} ; {va:04X}: {nm}')
            continue
        if len(blob) >= 16 and all(b == 0xFF for b in blob):
            w(f'    ds     {len(blob)}, $FF{"":<27} ; {start:04X}-{a-1:04X}: blank')
            continue
        for off in range(0, len(blob), 16):
            seg = blob[off:off + 16]
            asc = ''.join(chr(b) if 32 <= b < 127 else '.' for b in seg)
            w(f'    db     {", ".join("$%02X" % b for b in seg):<70} ; {start+off:04X}: {asc}')
    open(out_asm, 'w').write('\n'.join(out) + '\n')

    # ---- summary ----
    n_code = len(code_bytes)
    used = sum(1 for b in rom if b != 0xFF)
    subs = sorted(t for t in callers)
    lines = []
    L = lines.append
    L(f'## Bank {bank}')
    L('')
    L(f'- Instructions decoded: **{len(insns)}**, covering **{n_code}** bytes '
      f'({100*n_code/max(used,1):.0f} % of the {used} non-blank bytes).')
    L(f'- Subroutines (call targets): **{len(subs)}**. Branch/jump labels: '
      f'{sum(1 for v in labels.values() if v.startswith("loc_"))}.')
    L(f'- Jump tables decoded: **{len(jump_tables)}** '
      f'({", ".join(f"${t:04X}×{n}" for t, n in sorted(jump_tables.items()))}).')
    L(f'- Indirect jumps/calls left unresolved: **{len(indirect)}**.')
    L(f'- Data tables referenced by `#$8xxx` immediates: {sum(1 for v in labels.values() if v.startswith("tbl_"))}.')
    if bad:
        L(f'- Undecodable bytes reached: {len(bad)} (first at ${bad[0]:04X}).')
    L('')
    L('### Vectors')
    L('')
    L('| Vector | Target | Label |')
    L('|---|---|---|')
    for va in range(VEC_HI, VEC_LO - 1, -2):
        t = vectors[va]
        L(f'| ${va:04X} {VEC_NAMES.get(va, "")} | ${t:04X} | {labels.get(t, "")} |')
    L('')
    L('### Most-called subroutines')
    L('')
    L('| Subroutine | Calls |')
    L('|---|---|')
    for t in sorted(subs, key=lambda t: -len(callers[t]))[:15]:
        L(f'| {labels[t]} | {len(callers[t])} |')
    L('')
    L('### Memory accessed outside the EPROM and the register page')
    L('')
    L('Grouped into 256-byte pages: this shows the RAM area and any memory-mapped')
    L('chips (RTC/NVRAM, latches) on the external bus.')
    L('')
    pages = defaultdict(lambda: [set(), defaultdict(int)])
    for v, by in xref_ext.items():
        p = v & 0xFF00
        pages[p][0].add(v)
        for mn, sites in by.items():
            pages[p][1][mn] += len(sites)
    L('| Page | Distinct addresses | Accesses by instruction |')
    L('|---|---|---|')
    for p in sorted(pages):
        addrs, cnt = pages[p]
        desc = ', '.join(f'{m}×{n}' for m, n in sorted(cnt.items(), key=lambda x: -x[1])[:6])
        rng = f'${min(addrs):04X}-${max(addrs):04X}'
        L(f'| ${p:04X} ({rng}) | {len(addrs)} | {desc} |')
    if indirect:
        L('')
        L('### Indirect jumps/calls (likely jump tables)')
        L('')
        for ad, t in indirect[:30]:
            L(f'- ${ad:04X}: `{t}`')
    L('')
    s = '\n'.join(lines) + '\n'
    if out_sum:
        with open(out_sum, 'a') as f:
            f.write(s)
    print(s)


if __name__ == '__main__':
    main()

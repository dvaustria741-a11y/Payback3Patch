#!/usr/bin/env python3
"""Runs the patched hook (hook_shop_init) in unicorn on the real patched libpayback3.so with fake loc lists.
usage: test_helmet_shop.py <split_config.arm64_v8a.apk patched by patch_helmet_shop.py>"""
import struct, sys, zipfile
from unicorn import *
from unicorn.arm64_const import *
from elftools.elf.elffile import ELFFile
import io
d = zipfile.ZipFile(sys.argv[1]).read('lib/arm64-v8a/libpayback3.so')
elf = ELFFile(io.BytesIO(d))
BASE = 0x40000000          # a nonzero load bias, like a real device
uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
top = 0
for s in elf.iter_segments():
    if s['p_type'] == 'PT_LOAD': top = max(top, s['p_vaddr'] + s['p_memsz'])
uc.mem_map(BASE, (top + 0xfff) & ~0xfff)
for s in elf.iter_segments():
    if s['p_type'] == 'PT_LOAD':
        uc.mem_write(BASE + s['p_vaddr'], d[s['p_offset']:s['p_offset'] + s['p_filesz']])
HEAP = 0x70000000; uc.mem_map(HEAP, 0x100000); heap = [HEAP]
STACK = 0x7f000000; uc.mem_map(STACK, 0x10000)
LOC_PTR, LOC_CNT, LOC_CAP = 0x455f8e0, 0x455f950, 0x455f988
def alloc(n):
    p = heap[0]; heap[0] += (n + 15) & ~15; return p
def setlist(t, rows, cap=None):
    cap = cap or len(rows)
    p = alloc(max(cap, 1) * 12)
    for i, r in enumerate(rows): uc.mem_write(p + 12 * i, struct.pack('<fff', *r))
    uc.mem_write(BASE + LOC_PTR + 8 * t, struct.pack('<Q', p)); uc.mem_write(BASE + LOC_CNT + 4 * t, struct.pack('<i', len(rows))); uc.mem_write(BASE + LOC_CAP + 4 * t, struct.pack('<i', cap))
def getlist(t):
    p = struct.unpack('<Q', uc.mem_read(BASE + LOC_PTR + 8 * t, 8))[0]; n = struct.unpack('<i', uc.mem_read(BASE + LOC_CNT + 4 * t, 4))[0]; c = struct.unpack('<i', uc.mem_read(BASE + LOC_CAP + 4 * t, 4))[0]
    return n, c, [struct.unpack('<fff', uc.mem_read(p + 12 * i, 12)) for i in range(n)]
state = {'called': 0, 'realloc': 0}
def hook(uc_, addr, size, ud):
    a = addr - BASE
    if a == 0x5b5bc0:
        state['realloc'] += 1
        old, n = uc.reg_read(UC_ARM64_REG_X0), uc.reg_read(UC_ARM64_REG_X1)
        p = alloc(n)
        if old: uc.mem_write(p, bytes(uc.mem_read(old, min(n, 0x400))))
        uc.reg_write(UC_ARM64_REG_X0, p)
        uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_LR)); return
    if a == 0x3fddbc:
        state['called'] += 1; uc.emu_stop()
uc.hook_add(UC_HOOK_CODE, hook, begin=BASE + 0x5b5bc0, end=BASE + 0x5b5bc4)
uc.hook_add(UC_HOOK_CODE, hook, begin=BASE + 0x3fddbc, end=BASE + 0x3fddc0)
def run(label, cap_shift=0):
    nt = struct.unpack_from('<IIQQQQQQ', d, 0x40 + 8 * 0x38); cave = nt[3]
    site = struct.unpack_from('<I', d, 0x3d26bc)[0]; imm = site & 0x3ffffff; imm = imm - (1 << 26) if imm & (1 << 25) else imm
    entry = 0x3d26bc + imm * 4
    uc.reg_write(UC_ARM64_REG_SP, STACK + 0xf000); uc.reg_write(UC_ARM64_REG_LR, BASE + 0x1000)
    state['called'] = 0
    uc.emu_start(BASE + entry, BASE + 0x1000)
    return state['called']
# one shop (counter, weapon id 7, keeper, facing) + a second, farther keeper pair listed first
setlist(10, [(100.0, 5.0, 200.0)], cap=1)
setlist(11, [(7.0, 0.0, 0.0)], cap=1)
setlist(12, [(500.0, 5.0, 500.0), (101.0, 5.0, 203.0)], cap=2)
setlist(13, [(1.0, 0.0, 1.0), (101.0, 5.0, 205.0)], cap=2)
assert run('first') == 1, 'real SHOP_Init was not reached'
for t in (10, 11, 12, 13): print(t, getlist(t))
n10, _, l10 = getlist(10); assert n10 == 2 and abs(l10[1][0] - 107.0) < 1e-4 and abs(l10[1][2] - 200.0) < 1e-4
assert getlist(11)[0] == 2 and getlist(11)[2][1][0] == 7.0
n12, _, l12 = getlist(12); assert n12 == 3 and abs(l12[2][0] - 108.0) < 1e-4 and abs(l12[2][2] - 203.0) < 1e-4, 'keeper copy: nearest keeper to the counter, moved'
n13, _, l13 = getlist(13); assert n13 == 3 and abs(l13[2][0] - 108.0) < 1e-4 and abs(l13[2][2] - 205.0) < 1e-4, 'facing copy: same index as the keeper'
assert l10[0] == (100.0, 5.0, 200.0), 'shop 0 untouched'
print('first run ok, realloc calls', state['realloc'])
assert run('second') == 1
assert [getlist(t)[0] for t in (10, 11, 12, 13)] == [2, 2, 3, 3], 'second call must not add again'
print('second run adds nothing: ok')
# no shops at all: nothing added, real SHOP_Init still runs
for t in (10, 11, 12, 13): setlist(t, [], cap=0)
assert run('empty') == 1 and [getlist(t)[0] for t in (10, 11, 12, 13)] == [0, 0, 0, 0]
print('empty lists: ok')
print('ALL OK')

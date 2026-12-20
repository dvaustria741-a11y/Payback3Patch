#!/usr/bin/env python3
"""Unicorn test of the fog-skip code that patch_fogskip.py appends to the menu cave (the real patched bytes are executed).
usage: test_fogskip.py <split.apk before patch_fogskip> <split.apk after patch_fogskip>"""
import os, struct, sys, zipfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'scripts'))
import patch_menu as M, patch_fogskip as F
from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE
from unicorn.arm64_const import *

before = zipfile.ZipFile(sys.argv[1]).read(M.LIB)
after = zipfile.ZipFile(sys.argv[2]).read(M.LIB)
# 1. file-level diff: only the two sites, the phdr sizes and the appended code changed
diffs = [i for i in range(len(before)) if before[i] != after[i]]
sites = set()
for s in (F.SITE_D, F.SITE_E): sites.update(range(s, s + 4))
nt0 = struct.unpack_from('<IIQQQQQQ', before, M.PHDR_NOTE)
allowed = sites | set(range(M.PHDR_NOTE + 32, M.PHDR_NOTE + 48))
bad = [i for i in diffs if i not in allowed and i < len(before)]
assert not bad, 'unexpected byte changes at %s' % [hex(i) for i in bad[:10]]
assert len(after) > len(before)
nt = struct.unpack_from('<IIQQQQQQ', after, M.PHDR_NOTE)
assert nt[5] == nt[6] == len(after) - nt[2]
print('file diff OK: only 2 sites + phdr sizes changed, %d bytes appended' % (len(after) - len(before)))

cave_off, cave_sz = nt[2], nt[5]
BSS = F.BSS
CAVE = F.CAVE
D = F.SITE_D + 4 * (((M.w(after, F.SITE_D) & 0x3FFFFFF) ^ 0x2000000) - 0x2000000)
E = F.SITE_E + 4 * (((M.w(after, F.SITE_E) & 0x3FFFFFF) ^ 0x2000000) - 0x2000000)
assert M.w(after, F.SITE_D) >> 26 == 5 and M.w(after, F.SITE_E) >> 26 == 5 and CAVE <= D < E < CAVE + cave_sz
FOGP, X22P, STACK = 0x448f000, 0x44a0000, 0x7F000000
marks = {F.BACK_D: 'run', F.EPILOGUE: 'skip', F.BACK_E: 'E'}

uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
uc.mem_map(CAVE, (cave_sz + 0xFFF) & ~0xFFF); uc.mem_write(CAVE, bytes(after[cave_off:cave_off + cave_sz]))
uc.mem_map(BSS & ~0xFFF, 0x3000)
uc.mem_map(0x3c3000, 0x1000)                      # return targets
uc.mem_map(0x427e000, 0x1000); uc.mem_map(0x448f000, 0x1000); uc.mem_map(STACK, 0x1000)
for a in marks: uc.mem_write(a, struct.pack('<I', 0xD503201F))
seen = []
def hook(uc, addr, size, ud):
    if addr in marks: seen.append(marks[addr]); uc.emu_stop()
uc.hook_add(UC_HOOK_CODE, hook, begin=0x3c3000, end=0x3c4000)


def call(entry, val=None, x21_168=0x1234):
    global seen
    seen = []
    if val is not None: uc.mem_write(BSS + F.VAL_LICM, struct.pack('<I', val))
    uc.mem_write(0x427e168, struct.pack('<I', x21_168)); uc.mem_write(0x448f259, b'\x7f')
    regs = {}
    for i in range(0, 29):
        if i in (16, 17): continue
        v = 0x1111000000000000 + i * 0x101
        regs[i] = v; uc.reg_write(UC_ARM64_REG_X0 + i, v)
    uc.reg_write(UC_ARM64_REG_X21, 0x427e000); uc.reg_write(UC_ARM64_REG_X22, 0x448f000); regs[21] = 0x427e000; regs[22] = 0x448f000
    uc.reg_write(UC_ARM64_REG_SP, STACK + 0x800)
    uc.emu_start(entry, 0x3c3ffc, count=200)
    assert len(seen) == 1, seen
    for i, v in regs.items():
        if i == 8 and seen[0] == 'run' and entry == D: assert uc.reg_read(UC_ARM64_REG_X0 + 8) == x21_168, 'displaced ldr did not run'; continue
        assert uc.reg_read(UC_ARM64_REG_X0 + i) == v, 'x%d clobbered' % i
    return seen[0]

rd = lambda off: struct.unpack('<I', bytes(uc.mem_read(BSS + off, 4)))[0]
# Off: always runs
uc.mem_write(BSS + F.VAL_LICM, struct.pack('<I', 0))
assert [call(D) for _ in range(6)] == ['run'] * 6 and rd(F.LATCH) == 1
# latched Off stays Off even if the value changes later
assert [call(D, 1) for _ in range(4)] == ['run'] * 4
# On (fresh state): run, skip, run, skip ...
for off in (F.LATCH, F.FORCE, F.TOGF): uc.mem_write(BSS + off, b'\0\0\0\0')
assert [call(D, 1) for _ in range(8)] == ['run', 'skip'] * 4 and rd(F.LATCH) == 2
# latched On stays On when the value changes
assert [call(D, 0) for _ in range(4)] == ['run', 'skip'] * 2
# event site: sets FORCE, executes the displaced strb, returns to BACK_E
assert call(E) == 'E' and rd(F.FORCE) == 1 and bytes(uc.mem_read(0x448f259, 1)) == b'\0'
# frame after the event: forced run, next frame skipped (toggle was at 'run' state or not)
for off in (F.TOGF,): uc.mem_write(BSS + off, struct.pack('<I', 1))        # worst case: the next frame would have been a skip
assert call(D) == 'run' and rd(F.FORCE) == 0 and rd(F.TOGF) == 1
assert call(D) == 'skip' and call(D) == 'run'
# invalid value latched (>=2 stored as 3+) behaves like Off
for off in (F.LATCH, F.FORCE, F.TOGF): uc.mem_write(BSS + off, b'\0\0\0\0')
assert [call(D, 5) for _ in range(4)] == ['run'] * 4
print('fog skip emulation: PASS (Off=stock, On alternates, latch, event force-run, registers preserved)')

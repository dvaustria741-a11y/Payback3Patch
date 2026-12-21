#!/usr/bin/env python3
"""Emulates the FPS BOOST row plumbing of the patched v3.0.4 libpayback3.so (Unicorn), using the real cave code:
  * ensure(): builds both Graphics row tables in .bss (the new row sits after SHARP IMAGE, the end row and the back-link row follow it) and
    loads P3Patch.ini (4th byte of the grain word -> FPS BOOST value; the other bytes still load as before; a value >= 2 is ignored)
  * save_cfg(): writes the 12-byte P3Patch.ini with the FPS BOOST value in the 4th byte
usage: test_row.py <orig split.apk> <patched split.apk>
"""
import os, struct, sys, zipfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'scripts'))
import patch_menu as M
from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE
from unicorn.arm64_const import *

orig = zipfile.ZipFile(sys.argv[1]).read(M.LIB)
lib = zipfile.ZipFile(sys.argv[2]).read(M.LIB)
M.use_version(bytearray(orig))
words, L = M.build()
nt = struct.unpack_from('<IIQQQQQQ', lib, M.PHDR_NOTE)
cave = lib[nt[2]:nt[2] + nt[5]]
assert bytes(cave[8:len(words) * 4]) == struct.pack('<%dI' % len(words), *words)[8:], 'cave code differs from patch_menu.build()'   # first 8 bytes = table offset slot
STACK = 0x7F000000


def machine(flags=0):
    uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    uc.mem_map(M.CAVE, (len(cave) + 0xFFF) & ~0xFFF); uc.mem_write(M.CAVE, bytes(cave))
    uc.mem_map(0x5BC000, 0x20000); uc.mem_write(0x5BC9B0, lib[0x5B89B0:0x5B89B0 + 0x12CB8])    # .data.rel.ro: the original row tables (RELR slots unrelocated, as in the file)
    uc.mem_map(M.BSS & ~0xFFF, 0x3000)
    uc.mem_write(M.BSS, struct.pack('<I', flags))
    uc.mem_map(STACK, 0x10000); uc.mem_map(0x100000, 0x80000)                                   # stack, and the file API stub area (0x114000-0x118000)
    return uc


def run(uc, entry, ini=None, out=None):
    def hook(uc, addr, size, _):
        r = lambda n: uc.reg_read(n)
        if addr == M.F_OPEN: uc.reg_write(UC_ARM64_REG_X0, 0x77 if (ini is not None or r(UC_ARM64_REG_X1) == 3) else 0)
        elif addr == M.F_READ:
            n = min(r(UC_ARM64_REG_X2), len(ini)); uc.mem_write(r(UC_ARM64_REG_X1), ini[:n]); uc.reg_write(UC_ARM64_REG_X0, 1)   # fread-like: 1 item
        elif addr == M.F_WRITE: out.append(bytes(uc.mem_read(r(UC_ARM64_REG_X1), r(UC_ARM64_REG_X2)))); uc.reg_write(UC_ARM64_REG_X0, r(UC_ARM64_REG_X2))
        elif addr == M.F_CLOSE: pass
        else: return
        uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_X30))
    for a in (M.F_OPEN, M.F_READ, M.F_WRITE, M.F_CLOSE):
        uc.mem_write(a, struct.pack('<I', 0xD65F03C0))                                           # ret (the real file API is not mapped: write a stub there)
    uc.hook_add(UC_HOOK_CODE, hook, begin=0x114000, end=0x118000)
    uc.reg_write(UC_ARM64_REG_SP, STACK + 0x8000); uc.reg_write(UC_ARM64_REG_X30, 0x4444)
    uc.emu_start(entry, 0x4444, count=200000)


def rd(uc, a, n): return bytes(uc.mem_read(a, n))
def u32(b, o=0): return struct.unpack_from('<I', b, o)[0]
def u64(b, o=0): return struct.unpack_from('<Q', b, o)[0]


def fresh(ini, with_file_mem=True):
    uc = machine()
    return uc


MAGIC = struct.pack('<I', M.MAGIC)
for licm_byte, expect in ((0, 0), (1, 1), (2, 0), (255, 0)):                                    # >= 2 is ignored (stays Off)
    uc = fresh(None)
    ini = MAGIC + struct.pack('<I', 1 | (70 << 8) | (1 << 16) | (licm_byte << 24)) + struct.pack('<I', 0)
    run(uc, L['ensure'], ini)
    b = rd(uc, M.BSS, 0x400)
    assert (u32(b, M.VAL_GRAIN), u32(b, M.VAL_RD), u32(b, M.VAL_SHARP), u32(b, M.VAL_LICM)) == (1, 70, 1, expect), (licm_byte, [u32(b, o) for o in (4, 8, 12, M.VAL_LICM)])
    if licm_byte == 1:
        for tbl, term, old in ((M.BSS_TABLE, M.OLD_TERM, M.OLD_TABLE), (M.BSS_TABLE2, M.OLD_TERM2, M.OLD_TABLE2)):
            t = rd(uc, tbl, M.NROWS * 24)
            exp = bytearray(lib[old + M.DATA_DELTA:old + M.DATA_DELTA + 13 * 24])
            assert u64(bytes(exp), 7 * 24 + 8) == 0x5dc0f8 and u32(bytes(exp), 7 * 24 + 4) == 0xf3f, 'stock Shadows row not where expected'
            exp[7 * 24 + 8:7 * 24 + 16] = struct.pack('<Q', L['opt_shadow'])       # only change: Shadows row option list -> 5 entries incl. Off (0x820)
            assert t[:13 * 24] == bytes(exp), 'old rows changed'
            assert struct.unpack('<6I', rd(uc, L['opt_shadow'], 24)) == (0x9ee, 0x9e4, 0xf41, 0xf42, 0x820, 0xFFFFFFFF), 'Shadows option list'
            for k, (rid, vo) in enumerate(((M.ID_ROW, M.VAL_GRAIN), (M.ID_ROW2, M.VAL_RD), (M.ID_ROW3, M.VAL_SHARP), (M.ID_ROW4, M.VAL_LICM))):
                row = t[(13 + k) * 24:(14 + k) * 24]
                assert u32(row, 4) == rid and u64(row, 16) == M.BSS + vo, ('row', k)
            row = t[16 * 24:17 * 24]
            assert u32(row, 0) == 35 and u64(row, 8) == L['opt_grain'] and u32(rd(uc, L['opt_grain'], 12), 0) == M.ID_OPT, 'FPS BOOST row is not an Off / On cycler'
            term_rows = bytes(lib[term + M.DATA_DELTA:term + M.DATA_DELTA + 48])
            assert t[17 * 24:19 * 24] == term_rows and u32(t, 17 * 24) == 34 and u32(t, 18 * 24) == 1, 'end / back-link rows not copied behind the new row'
print('ensure(): both tables built (19 rows), ini loads the 4th byte (values >= 2 ignored)')
# no ini file: all Off
uc = fresh(None); run(uc, L['ensure'], None); b = rd(uc, M.BSS, 0x400)
assert u32(b, M.VAL_LICM) == 0 and u32(b, M.VAL_GRAIN) == 0
# wrong magic: ignored
uc = fresh(None); run(uc, L['ensure'], struct.pack('<III', 0x12345678, 0x01010101, 0)); b = rd(uc, M.BSS, 0x400)
assert u32(b, M.VAL_LICM) == 0
# save_cfg
for g, rdv, sh, lc in ((0, 100, 0, 0), (1, 70, 1, 1), (0, 100, 0, 1)):
    uc = fresh(None)
    uc.mem_write(M.BSS, struct.pack('<I', 3))
    for o, v in ((M.VAL_GRAIN, g), (M.VAL_RD, rdv), (M.VAL_SHARP, sh), (M.VAL_LICM, lc), (M.FPS_OFF, 60)): uc.mem_write(M.BSS + o, struct.pack('<I', v))
    out = []; run(uc, L['save_cfg'], MAGIC + b'\0' * 8, out)
    assert len(out) == 1 and len(out[0]) == 12 and out[0][:4] == MAGIC
    assert u32(out[0], 4) == g | (rdv << 8) | (sh << 16) | (lc << 24) and u32(out[0], 8) == 60, out
print('save_cfg(): ini = magic + (grain | distance<<8 | sharp<<16 | fpsboost<<24) + fps')

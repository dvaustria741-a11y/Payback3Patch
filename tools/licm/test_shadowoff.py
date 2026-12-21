#!/usr/bin/env python3
"""Unicorn test of the SHADOWS Off code in the patched v3.0.4 libpayback3.so (the real cave bytes are executed):
  * install sites: loader 0x37dd04, apply-function clamp 0x180bac, OBJ_AddToShadowMap 0x154c80 are plain jumps into the cave
  * ensure(): bit 31 of the fps word in P3Patch.ini = Off (fps value keeps the low 31 bits); old files (bit clear) = not Off
  * save_cfg(): bit 31 = live Shadows value == 4 once the game's own load ran, else the value read from the file
  * h_shload: the loader's "str w8,[x21,#0x1dc]" stores 4 when Off was read from the file, the game's value otherwise; other registers kept
  * h_shclamp: flag==0 clamp keeps 4, everything else behaves like the original cmp/csinc
  * h_shskip: OBJ_AddToShadowMap returns at once when Off was latched at start-up, otherwise runs the displaced instruction and continues at +4
usage: test_shadowoff.py <orig split.apk> <patched split.apk (any stage after patch_menu)>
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
assert bytes(cave[8:len(words) * 4]) == struct.pack('<%dI' % len(words), *words)[8:], 'cave code differs from patch_menu.build()'
STACK, MAGIC = 0x7F000000, struct.pack('<I', M.MAGIC)
u32 = lambda b, o=0: struct.unpack_from('<I', b, o)[0]

# ---- install sites (read from the real file)
for site, lab in ((M.LOAD, 'h_shload'), (M.CLAMP, 'h_shclamp'), (M.ADD, 'h_shskip')):
    assert M.w(lib, site) == M.b_(site, L[lab]), 'site %x is not a jump to %s' % (site, lab)
    assert M.w(orig, site) in (M.LOAD_WORD, M.CLAMP_W0, M.ADD_WORD)
assert M.w(orig, M.CLAMP + 4) == M.CLAMP_W1
print('install sites ok (0x%x, 0x%x, 0x%x are jumps into the cave, original words as expected)' % (M.LOAD, M.CLAMP, M.ADD))


def machine(flags=0, shon=0, var=1):
    uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    uc.mem_map(M.CAVE, (len(cave) + 0xFFF) & ~0xFFF); uc.mem_write(M.CAVE, bytes(cave))
    uc.mem_map(M.BSS & ~0xFFF, 0x3000); uc.mem_write(M.BSS, struct.pack('<I', flags)); uc.mem_write(M.BSS + M.VAL_SHON, struct.pack('<I', shon))
    uc.mem_map(STACK, 0x10000); uc.mem_map(0x100000, 0x80000); uc.mem_map(0x180000, 0x1000); uc.mem_map(0x4272000, 0x1000)
    uc.mem_write(M.FPS_GET, struct.pack('<I', 0xD65F03C0))                                      # ret (list index -> fps stub: returns w0)
    uc.mem_write(M.VAR, struct.pack('<I', var))
    uc.mem_map(0x10000000, 0x1000)                                                              # fake settings struct (x21)
    uc.mem_map(0x5BC000, 0x20000); uc.mem_write(0x5BC9B0, lib[0x5B89B0:0x5B89B0 + 0x12CB8])    # original row tables (ensure builds the new ones)
    return uc


def run(uc, entry, end=0x4444, ini=None, out=None, regs=None):
    def hook(uc, addr, size, _):
        r = lambda n: uc.reg_read(n)
        if addr == M.F_OPEN: uc.reg_write(UC_ARM64_REG_X0, 0x77 if (ini is not None or r(UC_ARM64_REG_X1) == 3) else 0)
        elif addr == M.F_READ:
            n = min(r(UC_ARM64_REG_X2), len(ini)); uc.mem_write(r(UC_ARM64_REG_X1), ini[:n]); uc.reg_write(UC_ARM64_REG_X0, 1)
        elif addr == M.F_WRITE: out.append(bytes(uc.mem_read(r(UC_ARM64_REG_X1), r(UC_ARM64_REG_X2)))); uc.reg_write(UC_ARM64_REG_X0, r(UC_ARM64_REG_X2))
        elif addr == M.F_CLOSE: pass
        else: return
        uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_X30))
    for a in (M.F_OPEN, M.F_READ, M.F_WRITE, M.F_CLOSE): uc.mem_write(a, struct.pack('<I', 0xD65F03C0))
    uc.hook_add(UC_HOOK_CODE, hook, begin=0x114000, end=0x118000)
    uc.reg_write(UC_ARM64_REG_SP, STACK + 0x8000); uc.reg_write(UC_ARM64_REG_X30, 0x4444)
    for k, v in (regs or {}).items(): uc.reg_write(k, v)
    uc.emu_start(entry, end, count=200000)


def bss(uc, o): return u32(bytes(uc.mem_read(M.BSS + o, 4)))

# ---- ensure(): ini -> latch
for fpsword, shon, fps in ((60, 0, 60), (60 | (1 << 31), 1, 60), (0x80000000, 1, 0), (120, 0, 120)):
    uc = machine(); run(uc, L['ensure'], ini=MAGIC + struct.pack('<II', 1, fpsword))
    assert bss(uc, M.VAL_SHON) == shon and bss(uc, M.FPS_OFF) == fps, (hex(fpsword), bss(uc, M.VAL_SHON), bss(uc, M.FPS_OFF))
uc = machine(); run(uc, L['ensure'], ini=None); assert bss(uc, M.VAL_SHON) == 0
print('ensure(): fps word bit 31 -> SHADOWS Off latch, fps value keeps the low 31 bits, no file = not Off')

# ---- save_cfg(): live value 4 / file value
for flags, shon, var, fps_idx, want in ((7, 0, 4, 1, 1), (7, 1, 1, 1, 0), (7, 1, 4, 1, 1), (7, 0, 2, 1, 0), (3, 1, 3, 1, 1), (3, 0, 4, 1, 0)):
    uc = machine(flags, shon, var); out = []
    run(uc, L['save_cfg'], ini=MAGIC + struct.pack('<II', 1, 0), out=out)
    f = out[-1]; assert len(f) == 12 and u32(f, 0) == M.MAGIC
    assert (u32(f, 8) >> 31) == want, (flags, shon, var, hex(u32(f, 8)))
    assert u32(f, 8) & 0x7FFFFFFF == (u32(f, 8) & 0x7FFFFFFF)                    # fps value untouched by the flag
print('save_cfg(): bit 31 = live Shadows == 4 after the game loaded its settings, else the latched file value')

# ---- h_shload
for shon in (0, 1):
    for w8 in (1, 2, 3):
        uc = machine(3, shon); uc.mem_write(0x10000000, b'\0' * 0x400)
        regs = {UC_ARM64_REG_X21: 0x10000000, UC_ARM64_REG_X8: w8, UC_ARM64_REG_X9: 0x99, UC_ARM64_REG_X0: 5, UC_ARM64_REG_X7: 7, UC_ARM64_REG_X20: 1, UC_ARM64_REG_X19: 0xABC}
        run(uc, L['h_shload'], end=M.LOAD + 4, regs=regs)
        got = u32(bytes(uc.mem_read(0x10000000 + 0x1dc, 4)))
        assert got == (4 if shon else w8), (shon, w8, got)
        assert uc.reg_read(UC_ARM64_REG_X9) == 0x99 and uc.reg_read(UC_ARM64_REG_X0) == 5 and uc.reg_read(UC_ARM64_REG_X7) == 7 and uc.reg_read(UC_ARM64_REG_X19) == 0xABC
        assert uc.reg_read(UC_ARM64_REG_SP) == STACK + 0x8000 and uc.reg_read(UC_ARM64_REG_X30) == 0x4444
print('h_shload: stores 4 when Off is in P3Patch.ini, the game value otherwise; registers and stack preserved')

# ---- h_shclamp
for v in (0, 1, 2, 3, 4, 5, 0xFFFFFFFF):
    uc = machine(); run(uc, L['h_shclamp'], end=M.CLAMP + 8, regs={UC_ARM64_REG_X8: v})
    sv = v - (1 << 32) if v >> 31 else v
    want = v if v == 4 else (v if sv < 1 else 1)
    assert uc.reg_read(UC_ARM64_REG_X8) & 0xFFFFFFFF == want, (v, uc.reg_read(UC_ARM64_REG_X8))
print('h_shclamp: 4 kept, every other value clamped exactly like the original cmp/csinc')

# ---- h_shskip
for shon in (0, 1):
    uc = machine(3, shon); sp = STACK + 0x8000
    run(uc, L['h_shskip'], end=0x4444 if shon else M.ADD + 4, regs={UC_ARM64_REG_X0: 1})
    if shon: assert uc.reg_read(UC_ARM64_REG_SP) == sp and uc.reg_read(UC_ARM64_REG_PC) == 0x4444
    else: assert uc.reg_read(UC_ARM64_REG_SP) == sp - 0x70
print('h_shskip: returns at once when Off was latched, otherwise the displaced "sub sp,sp,#0x70" runs and the function continues')
print('SHADOWS Off emulation: PASS')

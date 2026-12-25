#!/usr/bin/env python3
"""Unicorn test of the ON FOOT HUD hook chain of the patched libpayback3.so (v3.0.5): pause draw -> foot_hook -> camera + Scope buttons.
usage: test_hooks.py split_config.arm64_v8a.apk   (the output of scripts/build.sh / the patch scripts)
Stubs: glyph draw 0x24f004 (records id, colour, x, y), glyph width/height 0x24f6b4 / 0x24f6d8, tap test 0x205728, click sound 0x1caa50.
Checks: with a gun in hand the Scope glyph 0x2a2 is drawn with the colour of the pause button (no tint of its own); without one nothing is drawn."""
import struct, sys, zipfile
from unicorn import *
from unicorn.arm64_const import *

LIB = 'lib/arm64-v8a/libpayback3.so'
DRAW, GW, GH, TAP, SND = 0x24f004, 0x24f6b4, 0x24f6d8, 0x205728, 0x1caa50
SITE_FOOT = 0x201210
TAPFLAG_GOT, TAPFLAG = 0x5cc870, 0x6000000


def load(path):
    d = zipfile.ZipFile(path).read(LIB)
    uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    phoff, phentsize, phnum = struct.unpack_from('<QxxxxxxxxHH', d, 0x20)[0], 56, struct.unpack_from('<H', d, 0x38)[0]
    for i in range(phnum):
        t, fl, off, va, pa, fs, ms, al = struct.unpack_from('<IIQQQQQQ', d, phoff + i * 56)
        if t != 1: continue
        lo, hi = va & ~0xfff, (va + ms + 0xfff) & ~0xfff
        try: uc.mem_map(lo, hi - lo)
        except UcError: pass
        uc.mem_write(va, d[off:off + fs])
    for lo in (TAPFLAG & ~0xfff, 0x7ff0000):
        try: uc.mem_map(lo, 0x10000)
        except UcError: pass
    return uc, d


def foot_hook_target(d):
    w = struct.unpack_from('<I', d, SITE_FOOT)[0]
    assert w >> 26 == 0x25, 'no bl at the on-foot pause site'
    off = w & 0x3ffffff
    return SITE_FOOT + (off - (1 << 26) if off >> 25 else off) * 4


def run(path, weapon, colour=0xE6FFFFFF):
    uc, d = load(path)
    uc.mem_write(TAPFLAG_GOT, struct.pack('<Q', TAPFLAG)); uc.mem_write(TAPFLAG, struct.pack('<I', 0))
    # local ped lookup used by the Scope code: [0x2faeb70] slot, ped table 0x2fb2d40 (+0xc0 / +0xc2), weapon pointers at 0x2faed38, weapon id at +1540
    uc.mem_write(0x2faeb70, struct.pack('<i', 0))
    uc.mem_write(0x2fb2d40 + 0xc2, struct.pack('<H', 0xffff)); uc.mem_write(0x2fb2d40 + 0xc0, struct.pack('<H', 5))
    wp = 0x6001000; uc.mem_write(0x2faed38 + 5 * 8, struct.pack('<Q', wp)); uc.mem_write(wp + 1540, struct.pack('<I', weapon))
    calls = []
    def hook(uc_, addr, size, _):
        if addr == DRAW:
            x0 = uc.reg_read(UC_ARM64_REG_X0) & 0xffffffff; x1 = uc.reg_read(UC_ARM64_REG_X1) & 0xffffffff
            s0 = struct.unpack('<f', struct.pack('<I', uc.reg_read(UC_ARM64_REG_Q0) & 0xffffffff))[0]
            s1 = struct.unpack('<f', struct.pack('<I', uc.reg_read(UC_ARM64_REG_Q1) & 0xffffffff))[0]
            calls.append((x0, x1, s0, s1)); uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_LR))
        elif addr in (GW, GH):
            uc.reg_write(UC_ARM64_REG_Q0, struct.unpack('<I', struct.pack('<f', 100.0))[0]); uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_LR))
        elif addr == TAP:
            uc.reg_write(UC_ARM64_REG_X0, 0); uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_LR))
        elif addr in (0x5b5650, 0x5b57e0, 0x5b5a70, 0x5b5b00, 0x5b5800):   # diag dump libc stubs (clock, fopen, fwrite, fflush, fclose)
            uc_.reg_write(UC_ARM64_REG_X0, 0); uc_.reg_write(UC_ARM64_REG_PC, uc_.reg_read(UC_ARM64_REG_LR))
        elif addr == SND:
            uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_LR))
    for a in (DRAW, GW, GH, TAP, SND, 0x5b5650, 0x5b57e0, 0x5b5a70, 0x5b5b00, 0x5b5800): uc.hook_add(UC_HOOK_CODE, hook, None, a, a)
    uc.reg_write(UC_ARM64_REG_SP, 0x7ff8000); uc.reg_write(UC_ARM64_REG_LR, 0x7ff0000)
    uc.reg_write(UC_ARM64_REG_X0, 0x1a2); uc.reg_write(UC_ARM64_REG_X1, colour)
    uc.reg_write(UC_ARM64_REG_Q0, struct.unpack('<I', struct.pack('<f', 300.0))[0]); uc.reg_write(UC_ARM64_REG_Q1, struct.unpack('<I', struct.pack('<f', 80.0))[0])
    uc.emu_start(foot_hook_target(d), 0x7ff0000, count=20000)
    return calls


if __name__ == '__main__':
    apk = sys.argv[1]; ok = True
    for weapon, expect_scope in ((0, False), (1, True), (0x64, False)):
        calls = run(apk, weapon)
        ids = [hex(c[0]) for c in calls]; scope = [c for c in calls if c[0] == 0x2a2]
        print('weapon 0x%x: draws %s' % (weapon, ids))
        if bool(scope) != expect_scope: ok = False; print('  FAIL: scope drawn = %s' % bool(scope))
        for c in scope:
            if c[1] != 0xE6FFFFFF: ok = False; print('  FAIL: scope colour %08x != pause colour' % c[1])
        if 0x1a2 not in [c[0] for c in calls] or 0x1a4 not in [c[0] for c in calls]: ok = False; print('  FAIL: pause or camera glyph missing')
    print('OK' if ok else 'FAILED'); sys.exit(0 if ok else 1)

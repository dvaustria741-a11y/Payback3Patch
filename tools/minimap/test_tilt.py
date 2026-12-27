#!/usr/bin/env python3
"""Unicorn test of the minimap TILT hooks (tools/minimap/minimap.c) on the patched libpayback3.so (v3.0.5): runs the real patched bytes.
usage: test_tilt.py split_config.arm64_v8a.apk   (patch_menu.py + patch_minimap.py applied)
 1. entry_hook (0x454fd0): saves R (s2) and the caller lr in the bss words, then continues at 0x454fd4 with the stack frame of the original `sub sp,sp,#0x130`.
 2. hook_pt_a (0x455a30) and hook_pt_b (0x4559e0): the point is moved by the plane perspective, stored at [sp+0x58], sp / q16-q22 / x15-x17 / x0 unchanged,
    the flags of hook_pt_b are those of `tst w0,#0xff`; a caller outside the HUD function (or R = 0) leaves the point alone."""
import math, os, struct, sys, zipfile
from unicorn import *
from unicorn.arm64_const import *
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_minimap as T
MM = 0x537ecc0
A, K = 0.3, 1.6


def target(d, site):
    w = struct.unpack_from('<I', d, site)[0]; off = w & 0x3ffffff
    return site + (off - (1 << 26) if off >> 25 else off) * 4


def warp(x, y, cx, cy, R):
    dx, dy = x - cx, y - cy
    f = K / max(1 + A - A / (0.8 * R) * dy, 0.375)
    return cx + dx * f, cy + dy * f


def run(uc, start, stop, lr):
    uc.reg_write(UC_ARM64_REG_LR, lr); uc.emu_start(start, stop, count=2000)


def main(path):
    d = zipfile.ZipFile(path).read(T.LIB); uc, _ = T.load(path)
    sp0 = T.STACK + 0x80000; R = 157.0; CX, CY = 357.0, 222.0
    entry, pa, pb = target(d, 0x454fd0), target(d, 0x455a30), target(d, 0x4559e0)
    # 1. entry
    uc.reg_write(UC_ARM64_REG_SP, sp0); T.setf(uc, 2, R)
    run(uc, 0x454fd0, 0x454fd4, 0x1ff054)
    assert uc.reg_read(UC_ARM64_REG_SP) == sp0 - 0x130 and uc.reg_read(UC_ARM64_REG_PC) == 0x454fd4
    assert abs(T.rdf(uc, MM) - R) < 1e-6 and struct.unpack('<Q', bytes(uc.mem_read(MM + 8, 8)))[0] == 0x1ff054
    print('entry: R and caller lr saved, sp -= 0x130, continues at 0x454fd4')
    # 2. point hooks
    st = T.STACK + 0x70000; uc.mem_write(st, struct.pack('<ff', CX, CY))
    marks = {n: 0x1111111111111111 * (n - 14) for n in (15, 16, 17)}
    def prep(x, y, sp):
        uc.reg_write(UC_ARM64_REG_SP, sp); uc.reg_write(UC_ARM64_REG_X22, st)
        for n, v in marks.items(): uc.reg_write(UC_ARM64_REG_X0 + n, v)
        for n in range(16, 23): uc.reg_write(UC_ARM64_REG_Q0 + n, 0xABC0000 + n)
        T.setf(uc, 2, x); uc.reg_write(UC_ARM64_REG_Q0 + 2, T.f2i(x) | (T.f2i(y) << 32))
    def check_saved(sp):
        assert uc.reg_read(UC_ARM64_REG_SP) == sp
        for n, v in marks.items(): assert uc.reg_read(UC_ARM64_REG_X0 + n) == v, n
        for n in range(16, 23): assert uc.reg_read(UC_ARM64_REG_Q0 + n) == 0xABC0000 + n, n
    sp = sp0 - 0x130
    rows = []
    for (x, y) in ((CX, CY), (CX + 100, CY - 0.8 * R), (CX - 120, CY - 0.8 * R * 0.5), (CX + 150, CY + 0.8 * R), (CX - 50, CY + 100), (CX + 10, CY - 200)):
        ex, ey = warp(x, y, CX, CY, R)
        prep(x, y, sp); run(uc, pa, T.RET, T.RET); check_saved(sp)
        gx, gy = T.rdf(uc, sp + 0x58), T.rdf(uc, sp + 0x5c)
        assert abs(gx - ex) < 1e-2 and abs(gy - ey) < 1e-2, (x, y, gx, gy, ex, ey)
        # clipped path: the point is already in memory, w0 decides the flags
        for w0 in (0, 1):
            prep(0, 0, sp); uc.mem_write(sp + 0x58, struct.pack('<ff', x, y)); uc.reg_write(UC_ARM64_REG_X0, 0x300 | w0 if w0 else 0x300)
            run(uc, pb, T.RET, T.RET); check_saved(sp)
            hx, hy = T.rdf(uc, sp + 0x58), T.rdf(uc, sp + 0x5c)
            assert abs(hx - ex) < 1e-2 and abs(hy - ey) < 1e-2
            z = (uc.reg_read(UC_ARM64_REG_NZCV) >> 30) & 1
            assert z == (1 if (0x300 | w0 if w0 else 0x300) & 0xff == 0 else 0) and uc.reg_read(UC_ARM64_REG_X0) & 0xffffffff == (0x300 | w0 if w0 else 0x300)
        rows.append((x - CX, y - CY, gx - CX, gy - CY))
    print('points: hook_pt_a / hook_pt_b match the formula (dx, dy -> dx\', dy\'), registers, sp, flags kept:')
    for r in rows: print('   (%6.1f, %6.1f) -> (%6.1f, %6.1f)' % r)
    # gating: foreign caller, R = 0
    for what in ('lr', 'r'):
        if what == 'lr': uc.mem_write(MM + 8, struct.pack('<Q', 0x300000))
        else: uc.mem_write(MM + 8, struct.pack('<Q', 0x1ff054)); uc.mem_write(MM, struct.pack('<f', 0.0))
        prep(CX + 70, CY - 30, sp); run(uc, pa, T.RET, T.RET); check_saved(sp)
        assert abs(T.rdf(uc, sp + 0x58) - (CX + 70)) < 1e-4 and abs(T.rdf(uc, sp + 0x5c) - (CY - 30)) < 1e-4
    print('gating: caller outside the HUD function or R = 0 -> point unchanged')
    print('window: top edge scale %.2f, centre %.2f, bottom edge %.2f' % (K / (1 + A + A), K / (1 + A), K / (1 + A - A)))
    print('OK')


if __name__ == '__main__': main(sys.argv[1])

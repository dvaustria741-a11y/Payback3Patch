#!/usr/bin/env python3
"""Unicorn test of the minimap patch (scripts/patch_minimap.py) on the patched libpayback3.so (v3.0.5). Runs the GAME'S OWN code.
usage: test_minimap.py split_config.arm64_v8a.apk
 1. fan:  0x1fed10..0x1fedd4 (the 64 triangle loop) with sincosf (0x5b5c00) emulated and the triangle call 0x24d6e4 recorded:
          64 triangles, every rim point inside the rounded rectangle, convex, area = rounded rectangle, colour as patched.
 2. badge: 0x202594..0x202618 (glyph 0x169, "N"): drawn at the top-right corner for every heading.
 3. radius: hook_rad stores s1 * 0.8125 at [sp,#0x80], touches nothing else (sp, q30)."""
import math, struct, sys, zipfile
from unicorn import *
from unicorn.arm64_const import *

LIB = 'lib/arm64-v8a/libpayback3.so'
SINCOS, TRI, GW, GH, DRAW = 0x5b5c00, 0x24d6e4, 0x24f6b4, 0x24f6d8, 0x24f004
STACK, RET = 0x7000000, 0x7ff0000
KX, KY, KR = 0.92, 0.80, 0.28          # keep in sync with tools/minimap/minimap.c


def load(path):
    d = zipfile.ZipFile(path).read(LIB)
    uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    phoff, phnum = struct.unpack_from('<Q', d, 0x20)[0], struct.unpack_from('<H', d, 0x38)[0]
    for i in range(phnum):
        t, fl, off, va, pa, fs, ms, al = struct.unpack_from('<IIQQQQQQ', d, phoff + i * 56)
        if t != 1: continue
        lo, hi = va & ~0xfff, (va + ms + 0xfff) & ~0xfff
        try: uc.mem_map(lo, hi - lo)
        except UcError: pass
        uc.mem_write(va, d[off:off + fs])
    for lo in (STACK, RET): uc.mem_map(lo, 0x100000 if lo == STACK else 0x1000)
    return uc, d


def f2i(x): return struct.unpack('<I', struct.pack('<f', x))[0]
def i2f(x): return struct.unpack('<f', struct.pack('<I', x & 0xffffffff))[0]
def sreg(uc, n): return i2f(uc.reg_read(UC_ARM64_REG_Q0 + n))
def setf(uc, n, v): uc.reg_write(UC_ARM64_REG_Q0 + n, f2i(v))
def rdf(uc, a): return struct.unpack('<f', bytes(uc.mem_read(a, 4)))[0]
def wrf(uc, a, v): uc.mem_write(a, struct.pack('<f', v))


def common(uc, stubs):
    def hook(uc_, addr, size, _):
        if addr == SINCOS:
            x = sreg(uc, 0); p, q = uc.reg_read(UC_ARM64_REG_X0), uc.reg_read(UC_ARM64_REG_X1)
            wrf(uc, p, math.sin(x)); wrf(uc, q, math.cos(x))
        elif addr in (GW, GH): setf(uc, 0, 48.0)
        elif addr in stubs: stubs[addr](uc)
        else: return
        uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_LR))
    for a in (SINCOS, GW, GH, TRI, DRAW): uc.hook_add(UC_HOOK_CODE, hook, None, a, a)
    uc.reg_write(UC_ARM64_REG_SP, STACK + 0x80000); uc.reg_write(UC_ARM64_REG_LR, RET)


def test_fan(path, probe):
    uc, d = load(path); tris = []
    sp = STACK + 0x80000
    def tri(uc):
        g = lambda n: sreg(uc, n); st = lambda o: rdf(uc, sp + o)
        cols = [uc.reg_read(UC_ARM64_REG_X0 + k) & 0xffffffff for k in range(4)]
        tris.append(((g(0), g(1)), (g(4), g(5)), (st(0), st(8)), cols))
    common(uc, {TRI: tri})
    A, B, R = 357.0, 222.0, 157.0
    wrf(uc, sp + 0x13c, A); wrf(uc, sp + 0xb0, R); setf(uc, 9, B); setf(uc, 12, A); setf(uc, 15, R)
    uc.emu_start(0x1fed10, 0x1fedd4, count=200000)
    assert len(tris) == 64, len(tris)
    pts = [t[1] for t in tris]
    for (cx, cy), p2, p3, cols in tris:
        assert abs(cx - A) < 1e-3 and abs(cy - B) < 1e-3
        for x, y in (p2, p3):
            assert abs(x - A) <= KX * R + 0.01 and abs(y - B) <= KY * R + 0.01, (x, y)
        want = 0xffff00ff if probe else 0xff7f7f7f
        assert cols[1:] == [want] * 3, [hex(c) for c in cols]
    area = 0.0; n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]; x2, y2 = pts[(i + 1) % n]; area += x1 * y2 - x2 * y1
    cross = [(pts[(i + 1) % n][0] - pts[i][0]) * (pts[(i + 2) % n][1] - pts[(i + 1) % n][1]) - (pts[(i + 1) % n][1] - pts[i][1]) * (pts[(i + 2) % n][0] - pts[(i + 1) % n][0]) for i in range(n)]
    assert all(c >= -1e-3 for c in cross) or all(c <= 1e-3 for c in cross), 'rim is not convex'
    exact = R * R * (4 * KX * KY - (4 - math.pi) * KR * KR)
    print('fan: 64 triangles, rim inside %.0f x %.0f px, area %.0f (rounded rect %.0f, old circle %.0f)' % (2 * KX * R, 2 * KY * R, abs(area) / 2, exact, math.pi * R * R))
    assert abs(abs(area) / 2 - exact) / exact < 0.02
    return True


def test_badge(path):
    uc, d = load(path); seen = []
    sp = STACK + 0x80000
    def draw(uc): seen.append((uc.reg_read(UC_ARM64_REG_X0) & 0xffffffff, sreg(uc, 0), sreg(uc, 1)))
    common(uc, {DRAW: draw})
    A, B, R = 357.0, 222.0, 157.0
    wrf(uc, sp + 0x13c, A); wrf(uc, sp + 0x148, B); wrf(uc, sp + 0xb0, R); wrf(uc, sp + 0x68, 0.0)
    uc.reg_write(UC_ARM64_REG_X19, 0)
    for hd in (0.0, 1.0, 2.5, 4.0):
        seen.clear(); wrf(uc, sp + 0x68, hd)
        uc.reg_write(UC_ARM64_REG_SP, sp); uc.reg_write(UC_ARM64_REG_LR, RET); uc.reg_write(UC_ARM64_REG_X19, 0)
        uc.emu_start(0x202594, 0x202618, count=20000)
        (g, x, y), = seen; assert g == 0x169
        cx, cy = x + 24, y + 24
        ex = A + R * ((KX - KR) + KR * 0.70710678); ey = B - R * ((KY - KR) + KR * 0.70710678)
        assert abs(cx - ex) < 0.05 and abs(cy - ey) < 0.05, (cx, cy, ex, ey)
    print('badge: glyph 0x169 centred at (%.1f, %.1f) = top-right corner of the rectangle for every heading' % (ex, ey)); return True


def test_rad(path, d):
    uc, _ = load(path)
    nt = struct.unpack_from('<IIQQQQQQ', d, 0x40 + 8 * 0x38)
    # find hook_rad through the bl at 0x1feffc
    w = struct.unpack_from('<I', d, 0x1feffc)[0]; off = w & 0x3ffffff; tgt = 0x1feffc + (off - (1 << 26) if off >> 25 else off) * 4
    sp = STACK + 0x80000; uc.reg_write(UC_ARM64_REG_SP, sp); uc.reg_write(UC_ARM64_REG_LR, RET)
    setf(uc, 1, 150.0); uc.reg_write(UC_ARM64_REG_Q30, 0x1234567890abcdef)
    uc.emu_start(tgt, RET, count=100)
    assert abs(rdf(uc, sp + 0x80) - 150.0 * 0.8125) < 1e-4 and uc.reg_read(UC_ARM64_REG_SP) == sp and uc.reg_read(UC_ARM64_REG_Q30) == 0x1234567890abcdef
    print('radius: hook_rad stores %.2f (150 x 0.8125), sp and q30 unchanged' % rdf(uc, sp + 0x80)); return True


if __name__ == '__main__':
    p = sys.argv[1]; d = zipfile.ZipFile(p).read(LIB)
    probe = '--no-probe' not in sys.argv
    ok = test_fan(p, probe) and test_badge(p) and test_rad(p, d)
    print('OK' if ok else 'FAIL')

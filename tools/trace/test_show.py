#!/usr/bin/env python3
"""Unicorn test of the draw trace readout (trace_show in tools/hud/hud.c) on the patched libpayback3.so (v3.0.5): usage test_show.py <split_config.arm64_v8a.apk with the HUD images patch>
Fills the table at TRC with 20 entries (text and glyph call sites) and `paused` = 1, runs the on-foot hook chain once and checks: one text draw per entry with the line
`T|G|S|F <caller hex> x,y <text or id> xN`, three columns of 16 rows, and `paused` cleared. An empty table draws nothing."""
import os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'camera_btn'))
import test_hooks as T
from unicorn import *
from unicorn.arm64_const import *
TEXT_FN, TRC, A_RW, A_RH = 0x22f308, 0x537e700, 0x2ac5db8, 0x2ac5dbc
TABLE, REF = 0x2f99e44, 0x1a2
uc, d = T.load(sys.argv[1])
uc.mem_write(T.TAPFLAG_GOT, struct.pack('<Q', T.TAPFLAG)); uc.mem_write(T.TAPFLAG, struct.pack('<I', 0))
uc.mem_write(A_RW, struct.pack('<f', 2400.0)); uc.mem_write(A_RH, struct.pack('<f', 1080.0))
uc.mem_write(0x2faeb70, struct.pack('<i', 0)); uc.mem_write(0x2fb2d40 + 0xc2, struct.pack('<H', 0xffff)); uc.mem_write(0x2fb2d40 + 0xc0, struct.pack('<H', 5))
uc.mem_write(TABLE + REF * 28, struct.pack('<7f', 0, 0.1, 0.1, 0.2, 0.2, 100.0, 100.0))   # the pause glyph the hook borrows (w = h = 100)
st = {}
def intr(_u, intno, _):
    nr = uc.reg_read(UC_ARM64_REG_X8); x0, x1, x2 = (uc.reg_read(r) for r in (UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2)); ret = 0
    if nr == 113: uc.mem_write(x1, struct.pack('<qq', 1, 0))
    elif nr == 59: uc.mem_write(x0, struct.pack('<ii', 30, 31))
    elif nr == 64:
        try: st['pipe'] = bytes(uc.mem_read(x1, x2)); ret = x2
        except UcError: ret = -14
    elif nr == 63: uc.mem_write(x1, st['pipe'][:x2]); ret = x2
    else: raise RuntimeError('unexpected syscall %d' % nr)
    uc.reg_write(UC_ARM64_REG_X0, ret & 0xffffffffffffffff)
uc.hook_add(UC_HOOK_INTR, intr)
lines = []
def hook(_u, addr, size, _):
    if addr == TEXT_FN:
        s = bytes(uc.mem_read(uc.reg_read(UC_ARM64_REG_X1), 64)).split(b'\0')[0].decode()
        x = struct.unpack('<f', uc.reg_read(UC_ARM64_REG_Q0).to_bytes(16, 'little')[:4])[0]; y = struct.unpack('<f', uc.reg_read(UC_ARM64_REG_Q1).to_bytes(16, 'little')[:4])[0]
        lines.append((s, x, y))
    if addr in (T.DRAW, TEXT_FN, T.GW, T.GH, T.SND): uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_LR))
    if addr == T.TAP: uc.reg_write(UC_ARM64_REG_X0, 0); uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_LR))
for a in (T.DRAW, TEXT_FN, T.GW, T.GH, T.TAP, T.SND): uc.hook_add(UC_HOOK_CODE, hook, None, a, a)
def fill(n, paused):
    uc.mem_write(TRC, struct.pack('<IIII', n, n, paused, 0))
    for i in range(n):
        kind = 0 if i % 2 == 0 else 1; s = b'Gun shop' if kind == 0 else b'0a1b'
        uc.mem_write(TRC + 16 + 28 * i, struct.pack('<IHBBhhhh12s', 0x22f3bc + 0x10 * i, 3 + i, kind, 0, 1200 + i, 300 + i, 0, 0, s))
def frame():
    del lines[:]
    uc.reg_write(UC_ARM64_REG_SP, 0x7ff8000); uc.reg_write(UC_ARM64_REG_LR, 0x7ff0000)
    uc.reg_write(UC_ARM64_REG_X0, 0x1a2); uc.reg_write(UC_ARM64_REG_X1, 0xE6FFFFFF)
    uc.reg_write(UC_ARM64_REG_Q0, struct.unpack('<I', struct.pack('<f', 300.0))[0]); uc.reg_write(UC_ARM64_REG_Q1, struct.unpack('<I', struct.pack('<f', 80.0))[0])
    uc.emu_start(T.foot_hook_target(d), 0x7ff0000, count=60000)
fill(0, 1); frame(); base = len(lines)
fill(20, 1); frame()
mine = [l for l in lines if l[0][:2] in ('T ', 'G ')]
assert len(mine) == 20, (len(lines), base, lines[-3:])
assert mine[0][0] == 'T 22f3bc 1200,300 Gun shop x3', mine[0]
assert mine[1][0] == 'G 22f3cc 1201,301 0a1b x4', mine[1]
assert abs(mine[0][1] - 2400 * 0.02) < 0.01 and abs(mine[15][1] - 2400 * 0.02) < 0.01 and abs(mine[16][1] - 2400 * (0.02 + 0.325)) < 0.01, [m[1] for m in mine]
assert abs(mine[16][2] - 1080 * 0.12) < 0.01 and mine[1][2] > mine[0][2], [m[2] for m in mine]
assert struct.unpack('<I', bytes(uc.mem_read(TRC + 8, 4)))[0] == 0, 'paused must be cleared by the on-foot HUD'
fill(0, 1); frame(); assert len([l for l in lines if l[0][:2] in ('T ', 'G ')]) == 0
print('ok: trace readout draws', len(mine), 'lines in 3 columns, clears paused')

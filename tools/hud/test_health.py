#!/usr/bin/env python3
"""Unicorn test of the health bar (tools/hud/hud.c) on the patched libpayback3.so (v3.0.5).
usage: test_health.py split_config.arm64_v8a.apk
Runs the on-foot hook chain with a fake local ped (health int16 at +0x600) and a fake clock (syscall 113).
Checks: nothing extra is drawn on the first sight of the ped or without a ped; a health change draws the fill (cropped to health/100) and the frame;
the bar is fully opaque for 3 s, fading until 4.5 s, then hidden; health 0 draws the frame only; EFAULT-style garbage never matters."""
import os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'camera_btn'))
import test_hooks as T
from unicorn import *
from unicorn.arm64_const import *
TABLE, REF, OBJ, PEDS_TAB = 0x2f99e44, 0x1a2, 0x6002000, 0x2faed38 + 5 * 8


def main(path):
    uc, d = T.load(path)
    uc.mem_write(T.TAPFLAG_GOT, struct.pack('<Q', T.TAPFLAG)); uc.mem_write(T.TAPFLAG, struct.pack('<I', 0))
    uc.mem_write(0x2faeb70, struct.pack('<i', 0)); uc.mem_write(0x2fb2d40 + 0xc2, struct.pack('<H', 0xffff)); uc.mem_write(0x2fb2d40 + 0xc0, struct.pack('<H', 5))
    uc.mem_write(TABLE + REF * 28, struct.pack('<7f', 0, 0.1, 0.1, 0.2, 0.2, 100.0, 100.0))   # the pause glyph the hook borrows (w = h = 100)
    st = dict(now=0, calls=[])
    def intr(_u, intno, _):
        nr = uc.reg_read(UC_ARM64_REG_X8); x0, x1, x2 = (uc.reg_read(r) for r in (UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2)); ret = 0
        if nr == 113: uc.mem_write(x1, struct.pack('<qq', st['now'] // 1000000, st['now'] % 1000000 * 1000))
        elif nr == 59: uc.mem_write(x0, struct.pack('<ii', 30, 31))                     # pipe2: fds 30 (read), 31 (write)
        elif nr == 64:                                                                  # write to the pipe: EFAULT on an unmapped source (like the kernel)
            try: st['pipe'] = bytes(uc.mem_read(x1, x2)); ret = x2
            except UcError: ret = -14
        elif nr == 63: uc.mem_write(x1, st['pipe'][:x2]); ret = x2
        else: raise RuntimeError('unexpected syscall %d' % nr)
        uc.reg_write(UC_ARM64_REG_X0, ret & 0xffffffffffffffff)
    uc.hook_add(UC_HOOK_INTR, intr)
    def hook(_u, addr, size, _):
        lr = lambda: uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_LR))
        if addr == T.DRAW:
            ent = bytes(uc.mem_read(TABLE + REF * 28, 28)); w = struct.unpack_from('<f', ent, 20)[0]; u0, u1 = struct.unpack_from('<ff', ent, 4)[0], struct.unpack_from('<f', ent, 12)[0]
            st['calls'].append((uc.reg_read(UC_ARM64_REG_X0) & 0xffffffff, uc.reg_read(UC_ARM64_REG_X1) & 0xffffffff, w)); lr()
        elif addr in (T.GW, T.GH): uc.reg_write(UC_ARM64_REG_Q0, struct.unpack('<I', struct.pack('<f', 100.0))[0]); lr()
        elif addr == T.TAP: uc.reg_write(UC_ARM64_REG_X0, 0); lr()
        elif addr == T.SND: lr()
    for a in (T.DRAW, T.GW, T.GH, T.TAP, T.SND): uc.hook_add(UC_HOOK_CODE, hook, None, a, a)
    target = T.foot_hook_target(d); ok = True
    def frame(health=None, ped=True, t=None):
        if t is not None: st['now'] = int(t * 1e6)
        uc.mem_write(PEDS_TAB, struct.pack('<Q', OBJ if ped else 0))
        if health is not None: uc.mem_write(OBJ + 0x600, struct.pack('<h', health)); uc.mem_write(OBJ + 1540, struct.pack('<I', 0))
        st['calls'] = []
        uc.reg_write(UC_ARM64_REG_SP, 0x7ff8000); uc.reg_write(UC_ARM64_REG_LR, 0x7ff0000)
        uc.reg_write(UC_ARM64_REG_X0, 0x1a2); uc.reg_write(UC_ARM64_REG_X1, 0xE6FFFFFF)
        uc.reg_write(UC_ARM64_REG_Q0, struct.unpack('<I', struct.pack('<f', 300.0))[0]); uc.reg_write(UC_ARM64_REG_Q1, struct.unpack('<I', struct.pack('<f', 80.0))[0])
        uc.emu_start(target, 0x7ff0000, count=40000)
        return list(st['calls'])
    def check(cond, msg):
        nonlocal ok
        if not cond: ok = False; print('FAIL:', msg)
    base = len(frame(ped=False, t=1)); print('baseline draws', base)
    check(len(frame(100, t=2)) == base, 'first sight of the ped drew the bar')
    c = frame(100, t=3); check(len(c) == base, 'unchanged health drew the bar')
    c = frame(100, ped=False, t=3.5); check(len(c) == base, 'no ped drew the bar')
    c = frame(50, t=4); extra = c[-2:]; check(len(c) == base + 2, 'health change did not draw fill + frame (%d extra)' % (len(c) - base))
    full = None
    if len(c) == base + 2:
        fw, ff = extra[0][2], extra[1][2]; a = extra[0][1] >> 24; print('fill w', round(fw, 2), 'frame w', round(ff, 2), 'alpha', a)
        full = fw * 2
        check(extra[0][1] & 0xffffff == 0xa58ae5, 'fill colour (BGR) %06x' % (extra[0][1] & 0xffffff))
    c = frame(100, t=5); check(len(c) == base + 2 and abs(c[-2][2] - full) < 0.05, 'fill at full health should be %.2f, got %s' % (full or 0, c[-2:]))
    c = frame(100, t=5 + 2.9); check(len(c) == base + 2 and (c[-1][1] >> 24) > 200, 'still opaque at 2.9 s')
    a_full = c[-1][1] >> 24
    c = frame(100, t=5 + 3.75); check(len(c) == base + 2 and abs((c[-1][1] >> 24) - a_full * 0.5) <= 2, 'half faded at 3.75 s: alpha %d of %d' % (c[-1][1] >> 24, a_full))
    c = frame(100, t=5 + 4.6); check(len(c) == base, 'bar still drawn after the fade')
    c = frame(0, t=20); check(len(c) == base + 1, 'health 0 should draw the frame only, drew %d extra' % (len(c) - base))
    c = frame(-5, t=20.1); check(len(c) == base + 1, 'negative health must clamp to 0')
    c = frame(300, t=21); check(len(c) == base + 2 and abs(c[-2][2] - full) < 0.05, 'health above 100 must clamp to a full bar')
    print('OK' if ok else 'FAILED'); return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1]))

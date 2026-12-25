#!/usr/bin/env python3
"""Unicorn test of the player-object dump (tools/hud/hud.c diag_frame) on the patched libpayback3.so (v3.0.5).
usage: test_diag.py split_config.arm64_v8a.apk
Stubs: clock 0x5b5650, fopen 0x5b57e0, fwrite 0x5b5a70, fflush 0x5b5b00, fclose 0x5b5800, glyph draw/size/tap/sound as in tools/camera_btn/test_hooks.py.
Checks: one 16 + 4096 byte record per 2 s, taken from the local ped (slot 0x2faeb70, table 0x2fb2d40, ped pointers 0x2faed38 as in the Scope code), nothing while the ped pointer is 0, file closed after 60 records."""
import os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'camera_btn'))
import test_hooks as T
from unicorn import *
from unicorn.arm64_const import *
CLOCK, FOPEN, FWRITE, FFLUSH, FCLOSE = 0x5b5650, 0x5b57e0, 0x5b5a70, 0x5b5b00, 0x5b5800
PEDS_TAB, OBJ = 0x2faed38 + 5 * 8, 0x6002000


def main(path):
    uc, d = T.load(path)
    uc.mem_write(T.TAPFLAG_GOT, struct.pack('<Q', T.TAPFLAG)); uc.mem_write(T.TAPFLAG, struct.pack('<I', 0))
    uc.mem_write(0x2faeb70, struct.pack('<i', 0)); uc.mem_write(0x2fb2d40 + 0xc2, struct.pack('<H', 0xffff)); uc.mem_write(0x2fb2d40 + 0xc0, struct.pack('<H', 5))
    uc.mem_write(OBJ, bytes((i * 7) & 255 for i in range(0x1000)))
    st = dict(now=1000000, files=[], writes=[], flush=0, close=0, path=None)
    def ret(): uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_LR))
    def hook(_u, addr, size, _):
        r = lambda n: uc.reg_read(n)
        if addr == CLOCK:
            uc.mem_write(r(UC_ARM64_REG_X1), struct.pack('<qq', st['now'] // 1000000, st['now'] % 1000000 * 1000)); uc.reg_write(UC_ARM64_REG_X0, 0); ret()
        elif addr == FOPEN:
            st['path'] = uc.mem_read(r(UC_ARM64_REG_X0), 64).split(b'\0')[0].decode(); uc.reg_write(UC_ARM64_REG_X0, 0x6009000); ret()
        elif addr == FWRITE:
            n = r(UC_ARM64_REG_X1) * r(UC_ARM64_REG_X2); st['writes'].append(bytes(uc.mem_read(r(UC_ARM64_REG_X0), n))); uc.reg_write(UC_ARM64_REG_X0, r(UC_ARM64_REG_X2)); ret()
        elif addr == FFLUSH: st['flush'] += 1; uc.reg_write(UC_ARM64_REG_X0, 0); ret()
        elif addr == FCLOSE: st['close'] += 1; uc.reg_write(UC_ARM64_REG_X0, 0); ret()
        elif addr == T.DRAW: ret()
        elif addr in (T.GW, T.GH): uc.reg_write(UC_ARM64_REG_Q0, struct.unpack('<I', struct.pack('<f', 100.0))[0]); ret()
        elif addr == T.TAP: uc.reg_write(UC_ARM64_REG_X0, 0); ret()
        elif addr == T.SND: ret()
    for a in (CLOCK, FOPEN, FWRITE, FFLUSH, FCLOSE, T.DRAW, T.GW, T.GH, T.TAP, T.SND): uc.hook_add(UC_HOOK_CODE, hook, None, a, a)
    target = T.foot_hook_target(d); ok = True
    def frame():
        uc.reg_write(UC_ARM64_REG_SP, 0x7ff8000); uc.reg_write(UC_ARM64_REG_LR, 0x7ff0000)
        uc.reg_write(UC_ARM64_REG_X0, 0x1a2); uc.reg_write(UC_ARM64_REG_X1, 0xE6FFFFFF)
        uc.reg_write(UC_ARM64_REG_Q0, struct.unpack('<I', struct.pack('<f', 300.0))[0]); uc.reg_write(UC_ARM64_REG_Q1, struct.unpack('<I', struct.pack('<f', 80.0))[0])
        uc.emu_start(target, 0x7ff0000, count=20000)
    frame(); frame()
    if st['writes']: ok = False; print('FAIL: wrote with a null player pointer')
    uc.mem_write(PEDS_TAB, struct.pack('<Q', OBJ))
    frame(); frame()
    if len(st['writes']) != 2 or st['path'] != '/storage/emulated/0/Download/P3Obj.bin': ok = False; print('FAIL: first record', len(st['writes']), st['path'])
    else:
        hdr = struct.unpack('<QQ', st['writes'][0])
        if hdr[1] != OBJ or len(st['writes'][1]) != 0x1000 or st['writes'][1] != bytes((i * 7) & 255 for i in range(0x1000)): ok = False; print('FAIL: record contents', hdr)
    for k in range(70):
        st['now'] += 2100000; frame()
    recs = len(st['writes']) // 2
    print('records', recs, 'fflush', st['flush'], 'fclose', st['close'])
    if recs != 60 or st['close'] != 1: ok = False; print('FAIL: expected 60 records and one fclose')
    print('OK' if ok else 'FAILED'); return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1]))

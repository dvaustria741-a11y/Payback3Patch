#!/usr/bin/env python3
"""Unicorn test of the local-ped dump (tools/hud/hud.c diag_frame) on the patched libpayback3.so (v3.0.5).
usage: test_diag.py split_config.arm64_v8a.apk
The dump uses raw syscalls (clock_gettime 113, openat 56, write 64, close 57), so a bad ped pointer gives EFAULT instead of a crash.
Record layout in Download/P3Obj.bin: 4096 bytes of the ped, then a 16 byte header (ms since start, ped address).
Checks: no write while the ped pointer is 0; one record per 2 s; a ped whose 4096 byte read runs off the mapping neither crashes nor writes a header;
the file is closed after 60 records."""
import os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'camera_btn'))
import test_hooks as T
from unicorn import *
from unicorn.arm64_const import *
PEDS_TAB, OBJ, BAD = 0x2faed38 + 5 * 8, 0x6002000, 0x600f800   # BAD: the Scope code can read it, a 4096 byte read runs off the mapping


def main(path):
    uc, d = T.load(path)
    uc.mem_write(T.TAPFLAG_GOT, struct.pack('<Q', T.TAPFLAG)); uc.mem_write(T.TAPFLAG, struct.pack('<I', 0))
    uc.mem_write(0x2faeb70, struct.pack('<i', 0)); uc.mem_write(0x2fb2d40 + 0xc2, struct.pack('<H', 0xffff)); uc.mem_write(0x2fb2d40 + 0xc0, struct.pack('<H', 5))
    data = bytes((i * 7) & 255 for i in range(0x1000)); uc.mem_write(OBJ, data)
    st = dict(now=1000000, writes=[], opens=[], close=0)
    def intr(_u, intno, _):
        r = lambda n: uc.reg_read(n); nr = r(UC_ARM64_REG_X8)
        if nr == 113: uc.mem_write(r(UC_ARM64_REG_X1), struct.pack('<qq', st['now'] // 1000000, st['now'] % 1000000 * 1000)); uc.reg_write(UC_ARM64_REG_X0, 0)
        elif nr == 56: st['opens'].append(bytes(uc.mem_read(r(UC_ARM64_REG_X1), 40)).split(b'\0')[0].decode()); uc.reg_write(UC_ARM64_REG_X0, 3)
        elif nr == 64:
            try: b = bytes(uc.mem_read(r(UC_ARM64_REG_X1), r(UC_ARM64_REG_X2))); st['writes'].append(b); uc.reg_write(UC_ARM64_REG_X0, len(b))
            except UcError: uc.reg_write(UC_ARM64_REG_X0, (-14) & 0xffffffffffffffff)
        elif nr == 57: st['close'] += 1; uc.reg_write(UC_ARM64_REG_X0, 0)
        else: raise RuntimeError('unexpected syscall %d' % nr)
    uc.hook_add(UC_HOOK_INTR, intr)
    def hook(_u, addr, size, _):
        if addr == T.DRAW or addr == T.SND: uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_LR))
        elif addr in (T.GW, T.GH): uc.reg_write(UC_ARM64_REG_Q0, struct.unpack('<I', struct.pack('<f', 100.0))[0]); uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_LR))
        elif addr == T.TAP: uc.reg_write(UC_ARM64_REG_X0, 0); uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_LR))
    for a in (T.DRAW, T.GW, T.GH, T.TAP, T.SND): uc.hook_add(UC_HOOK_CODE, hook, None, a, a)
    target = T.foot_hook_target(d); ok = True
    def frame():
        uc.reg_write(UC_ARM64_REG_SP, 0x7ff8000); uc.reg_write(UC_ARM64_REG_LR, 0x7ff0000)
        uc.reg_write(UC_ARM64_REG_X0, 0x1a2); uc.reg_write(UC_ARM64_REG_X1, 0xE6FFFFFF)
        uc.reg_write(UC_ARM64_REG_Q0, struct.unpack('<I', struct.pack('<f', 300.0))[0]); uc.reg_write(UC_ARM64_REG_Q1, struct.unpack('<I', struct.pack('<f', 80.0))[0])
        uc.emu_start(target, 0x7ff0000, count=20000)
    frame(); frame()
    if st['writes'] or st['opens']: ok = False; print('FAIL: wrote with a null ped pointer')
    uc.mem_write(PEDS_TAB, struct.pack('<Q', BAD)); st['now'] += 5000000; frame()
    if len(st['writes']) or st['close']: ok = False; print('FAIL: bad pointer wrote something', len(st['writes']))
    print('bad pointer survived, opens', st['opens'])
    uc.mem_write(PEDS_TAB, struct.pack('<Q', OBJ)); st['now'] += 5000000
    frame(); frame()
    if len(st['writes']) != 2 or st['opens'][0] != '/storage/emulated/0/Download/P3Obj.bin': ok = False; print('FAIL: first record', len(st['writes']), st['opens'])
    else:
        hdr = struct.unpack('<QQ', st['writes'][1])
        if st['writes'][0] != data or hdr[1] != OBJ: ok = False; print('FAIL: record contents', hdr)
    for k in range(70):
        st['now'] += 2100000; frame()
    recs = len(st['writes']) // 2
    print('records', recs, 'close', st['close'])
    if recs != 59 or st['close'] != 1: ok = False; print('FAIL: expected 59 records (1 slot spent on the bad pointer) and one close')
    print('OK' if ok else 'FAILED'); return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1]))

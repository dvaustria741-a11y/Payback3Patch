#!/usr/bin/env python3
"""Unicorn test of the vehicle mode of the draw trace (build with P3_TRACE=1 P3_TRACE_MODE=vehicle P3_LAYOUT=0): usage [P3_VCODE=25] test_trace_vehicle.py <patched split_config.arm64_v8a.apk>
In a vehicle every draw is logged (whole screen, one entry per call site, text string / glyph id, x, y) except the text function's own per-character glyph calls; on foot nothing is logged;
the arguments and the displaced first instruction are preserved."""
import io, json, os, struct, sys, zipfile
from unicorn import *
from unicorn.arm64_const import *
from elftools.elf.elffile import ELFFile
H = os.path.dirname(os.path.abspath(__file__)); R = os.path.join(H, '..', '..')
V306 = os.environ.get('P3_VCODE', '') == '25'
S = {int(k, 16): int(v, 16) for k, v in json.load(open(os.path.join(R, 'tools', 'port', 'sites306.json'))).items()} if V306 else {}
M = {int(k, 16): int(v[0], 16) for k, v in json.load(open(os.path.join(R, 'tools', 'port', 'map306.json'))).items()} if V306 else {}
A = lambda x: S.get(x, M.get(x, x)) if V306 else x
lib = zipfile.ZipFile(sys.argv[1]).read('lib/arm64-v8a/libpayback3.so'); e = ELFFile(io.BytesIO(lib))
mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM); BASE = 0x10000000; mu.mem_map(BASE, 0x6000000)
for s in e.iter_segments():
    if s['p_type'] == 'PT_LOAD': mu.mem_write(BASE + s['p_vaddr'], lib[s['p_offset']:s['p_offset'] + s['p_filesz']])
STK = 0x20000000; mu.mem_map(STK, 0x10000); HEAP = 0x30000000; mu.mem_map(HEAP, 0x10000)
RW, RH, INVEH, TRC = A(0x2ac5db8), A(0x2ac5dbc), A(0x537e3d8), A(0x537e700)
mu.mem_write(BASE + RW, struct.pack('<f', 2400.0)); mu.mem_write(BASE + RH, struct.pack('<f', 1080.0))
mu.mem_write(HEAP + 0x100, b'Police bike\0')
TEXT, GLYPH = A(0x22f308), A(0x24f004)
def run(fn, frame, lr_off, x, y):
    sp0 = STK + 0x8000; mu.reg_write(UC_ARM64_REG_SP, sp0); args = [0x1d7, HEAP + 0x100, 7, 8, 9, 10, 11, 12]
    for i, a in enumerate(args): mu.reg_write(UC_ARM64_REG_X0 + i, a)
    for i, v in enumerate((x, y, 3.0, 4.0)): mu.reg_write(UC_ARM64_REG_Q0 + i, int.from_bytes(struct.pack('<f', v) + b'\0' * 12, 'little'))
    mu.reg_write(UC_ARM64_REG_X30, BASE + lr_off); done = {}
    def at(uc, a, sz, ud):
        done['x'] = [uc.reg_read(UC_ARM64_REG_X0 + i) for i in range(8)]; done['sp'] = uc.reg_read(UC_ARM64_REG_SP); uc.emu_stop()
    h = mu.hook_add(UC_HOOK_CODE, at, begin=BASE + fn + 4, end=BASE + fn + 4); mu.emu_start(BASE + fn, 0, count=3000); mu.hook_del(h)
    assert done and done['x'] == args and done['sp'] == sp0 - frame, done
def table():
    n, tot, paused, pad = struct.unpack('<IIII', bytes(mu.mem_read(BASE + TRC, 16))); ents = []
    for i in range(n):
        off, hits, kind, _, x, y, x2, y2, s = struct.unpack('<IHBBhhhh12s', bytes(mu.mem_read(BASE + TRC + 16 + 28 * i, 28))); ents.append((kind, off, hits, x, y, s.split(b'\0')[0]))
    return n, pad, ents
LR = 0x2e0000
run(TEXT, 0xa0, LR, 300.0, 500.0); assert table()[0] == 0                                # on foot: nothing
mu.mem_write(BASE + INVEH, b'\x01')
run(TEXT, 0xa0, LR, 2000.0, 200.0); run(GLYPH, 0x70, LR + 4, 300.0, 500.0); run(TEXT, 0xa0, LR, 1990.0, 210.0)
n, pad, ents = table(); assert n == 2 and pad == 1, (n, pad, ents)                       # whole screen, one entry per call site, vehicle-mode table
assert ents[0] == (0, LR, 2, 1990, 210, b'Police bike') and ents[1][0] == 1 and ents[1][5] == b'01d7' and ents[1][3:5] == (300, 500), ents
run(TEXT, 0xa0, TEXT + 0x400, 10.0, 10.0); run(GLYPH, 0x70, TEXT + 0x400, 10.0, 10.0); assert table()[0] == 2           # inside the text function: skipped
run(TEXT, 0xa0, 0x5380100, 10.0, 10.0); assert table()[0] == 2                          # our own cave
print('ok: vehicle HUD trace (%s)' % ('3.0.6' if V306 else '3.0.5'))

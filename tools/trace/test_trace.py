#!/usr/bin/env python3
"""Unicorn test of the HUD draw trace on the real patched lib (built with P3_TRACE=1): usage [P3_VCODE=25] test_trace.py <patched split_config.arm64_v8a.apk>
Calls each hooked draw function: the trampoline must log the call (kind, caller address, text / id, x, y), keep one entry per call site (hits++), ignore calls in a vehicle or on the left half,
and arrive at function + 4 with every argument register (x0..x7, d0..d3) unchanged and the displaced first instruction done."""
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
W, Hh = 2000.0, 1000.0
RW, RH, INVEH, TRC = A(0x2ac5db8), A(0x2ac5dbc), A(0x537e3d8), A(0x537e700)
mu.mem_write(BASE + RW, struct.pack('<f', W)); mu.mem_write(BASE + RH, struct.pack('<f', Hh))
FUNCS = [(0, A(0x22f308), 0xa0), (1, A(0x24f004), 0x70), (2, A(0x24b4a4), 0x60), (3, A(0x24f8b8), 0x50)]
mu.mem_write(HEAP + 0x100, b'Knife\0')
def run(kind, fn, frame, lr_off, x, y):
    mu.reg_write(UC_ARM64_REG_SP, STK + 0x8000); sp0 = STK + 0x8000
    args = [0x1d7, HEAP + 0x100, 7, 8, 9, 10, 11, 12]
    for i, a in enumerate(args): mu.reg_write(UC_ARM64_REG_X0 + i, a)
    for i, v in enumerate((x, y, 3.0, 4.0)): mu.reg_write(UC_ARM64_REG_Q0 + i, int.from_bytes(struct.pack('<d', v) if False else struct.pack('<f', v) + b'\0' * 12, 'little'))
    mu.reg_write(UC_ARM64_REG_X30, BASE + lr_off)
    done = {}
    def at_plus4(uc, a, sz, ud):
        done['x'] = [uc.reg_read(UC_ARM64_REG_X0 + i) for i in range(8)]; done['sp'] = uc.reg_read(UC_ARM64_REG_SP)
        done['s'] = [struct.unpack('<f', uc.reg_read(UC_ARM64_REG_Q0 + i).to_bytes(16, 'little')[:4])[0] for i in range(4)]; uc.emu_stop()
    h = mu.hook_add(UC_HOOK_CODE, at_plus4, begin=BASE + fn + 4, end=BASE + fn + 4)
    mu.emu_start(BASE + fn, 0, count=2000); mu.hook_del(h)
    assert done, 'did not reach function + 4'
    assert done['x'] == args and done['s'] == [x, y, 3.0, 4.0], done          # arguments untouched
    assert done['sp'] == sp0 - frame, (hex(done['sp']), hex(sp0 - frame))      # displaced instruction (pre-index stp / str) ran
def table():
    n, tot = struct.unpack('<II', bytes(mu.mem_read(BASE + TRC, 8))); ents = []
    for i in range(n):
        k, hits, off, x, y, x2, y2, s = struct.unpack('<IIQffff16s', bytes(mu.mem_read(BASE + TRC + 8 + 48 * i, 48))); ents.append((k, hits, off, x, y, s.split(b'\0')[0]))
    return n, tot, ents
LR = 0x2e0000
for k, fn, frame in FUNCS: run(k, fn, frame, LR + 4 * k, 1850.0, 100.0)
n, tot, ents = table(); assert n == 4 and tot == 4, (n, tot)
assert ents[0] == (0, 1, LR, 1850.0, 100.0, b'Knife'), ents[0]
assert ents[1][0] == 1 and ents[1][5] == b'01d7' and ents[1][2] == LR + 4, ents[1]
run(0, FUNCS[0][1], FUNCS[0][2], LR, 1800.0, 110.0)
n, tot, ents = table(); assert n == 4 and ents[0][1] == 2 and ents[0][3] == 1800.0 and ents[0][4] == 110.0, ents[0]      # same call site: hits++
run(0, FUNCS[0][1], FUNCS[0][2], LR + 0x100, 500.0, 100.0); assert table()[0] == 4                                           # left half: ignored
mu.mem_write(BASE + INVEH, b'\x01'); run(0, FUNCS[0][1], FUNCS[0][2], LR + 0x200, 1850.0, 100.0); assert table()[0] == 4      # in a vehicle: ignored
mu.mem_write(BASE + INVEH, b'\0'); run(0, FUNCS[0][1], FUNCS[0][2], 0x5380100, 1850.0, 100.0); assert table()[0] == 4          # call from the patch cave (our own text): ignored
print('ok: HUD trace (%s): 4 hooks log call sites, arguments and displaced instruction preserved' % ('3.0.6' if V306 else '3.0.5'))

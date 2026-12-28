#!/usr/bin/env python3
"""Unicorn test of the on-foot HUD layout on the real patched lib: usage [P3_VCODE=25] test_layout.py <patched split_config.arm64_v8a.apk>
Calls the hooked text and glyph draw functions with the return address of a listed call site: x / y (s0, s1) must be offset (stars: +0.7717 W, cluster: +0.07 H), the other arguments, s2, s3,
x0..x7 and the displaced first instruction (sp) must be untouched; unlisted call sites, a vehicle and a bad screen size change nothing."""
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
STK = 0x20000000; mu.mem_map(STK, 0x10000)
W, Hh = 2400.0, 1080.0
RW, RH, INVEH = A(0x2ac5db8), A(0x2ac5dbc), A(0x537e3d8)
def setwh(w, h): mu.mem_write(BASE + RW, struct.pack('<f', w)); mu.mem_write(BASE + RH, struct.pack('<f', h))
setwh(W, Hh)
FN = {0: (A(0x22f308), 0xa0), 1: (A(0x24f004), 0x70)}
def run(kind, lr, x, y):
    fn, frame = FN[kind]; sp0 = STK + 0x8000; mu.reg_write(UC_ARM64_REG_SP, sp0)
    args = [0x1d7, 0x2000, 7, 8, 9, 10, 11, 12]
    for i, a in enumerate(args): mu.reg_write(UC_ARM64_REG_X0 + i, a)
    for i, v in enumerate((x, y, 3.0, 4.0)): mu.reg_write(UC_ARM64_REG_Q0 + i, int.from_bytes(struct.pack('<f', v) + b'\0' * 12, 'little'))
    mu.reg_write(UC_ARM64_REG_X30, BASE + lr); done = {}
    def at(uc, a, sz, ud):
        done['x'] = [uc.reg_read(UC_ARM64_REG_X0 + i) for i in range(8)]; done['sp'] = uc.reg_read(UC_ARM64_REG_SP)
        done['s'] = [struct.unpack('<f', uc.reg_read(UC_ARM64_REG_Q0 + i).to_bytes(16, 'little')[:4])[0] for i in range(4)]; uc.emu_stop()
    h = mu.hook_add(UC_HOOK_CODE, at, begin=BASE + fn + 4, end=BASE + fn + 4); mu.emu_start(BASE + fn, 0, count=5000); mu.hook_del(h)
    assert done and done['x'] == args and done['sp'] == sp0 - frame and done['s'][2:] == [3.0, 4.0], done
    return done['s'][0], done['s'][1]
near = lambda a, b: abs(a - b) < 0.01
STARS = [A(0x2013f4), A(0x2014ac)]; CLUSTER = [A(x) for x in (0x20e2b8, 0x20e298, 0x20e7f0, 0x20e620, 0x20e650, 0x20e7b8, 0x2a3a08, 0x2a3a24)]
for lr in STARS:
    x, y = run(1, lr, 262.0, 30.0); assert near(x, 262.0 + 0.7717 * W) and near(y, 30.0), (hex(lr), x, y)
for i, lr in enumerate(CLUSTER):
    x, y = run(0 if i not in (5,) else 1, lr, 2158.0, 63.0); assert near(x, 2158.0) and near(y, 63.0 + 0.07 * Hh), (hex(lr), x, y)
assert run(0, 0x2e0000, 2158.0, 63.0) == (2158.0, 63.0)                      # an unlisted call site
assert run(0, 0x5380100, 2158.0, 63.0) == (2158.0, 63.0)                     # a call from the patch cave
mu.mem_write(BASE + INVEH, b'\x01'); assert run(1, STARS[0], 262.0, 30.0) == (262.0, 30.0)   # in a vehicle
mu.mem_write(BASE + INVEH, b'\0'); setwh(100.0, 100.0); assert run(0, CLUSTER[0], 2158.0, 63.0) == (2158.0, 63.0)   # bad screen size
setwh(1920.0, 1080.0); x, y = run(1, STARS[0], 200.0, 20.0); assert near(x, 200.0 + 0.7717 * 1920.0), x   # follows the resolution
print('ok: HUD layout (%s): stars +0.7717 W, cluster +0.07 H on foot, nothing else touched' % ('3.0.6' if V306 else '3.0.5'))

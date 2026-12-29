#!/usr/bin/env python3
"""Unicorn test of the on-foot HUD layout on the real patched lib: usage [P3_VCODE=25] test_layout.py <patched split_config.arm64_v8a.apk>
Calls the hooked text / glyph draw functions with the return address of each listed call site (2400 x 1080): stars and the weapon icon must continue in the scaled glyph draw 0x24b4a4 with the new rectangle,
ammo / name / money text must arrive at the text function + 4 with the new x / y; every other argument, the displaced first instruction and unlisted call sites, a vehicle and a bad screen size must not change.
Also checks the slot loop patch words (tap test skipped, other slots go to the loop head)."""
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
def w32(a): return struct.unpack('<I', bytes(mu.mem_read(BASE + a, 4)))[0]
# slot loop patch words
tb, bn, cont, head = A(0x20e304), A(0x20e334), A(0x20e330), A(0x20e2c0)
i = w32(tb); assert i >> 26 == 5 and tb + (((i & 0x3ffffff) ^ 0x2000000) - 0x2000000) * 4 == cont, hex(i)
i = w32(bn); off = (i >> 5) & 0x7ffff; off -= (1 << 19) if off >> 18 else 0
assert (i & 0xff00001f) == 0x54000001 and bn + off * 4 == head, hex(i)
W, Hh = 2400.0, 1080.0
RW, RH, INVEH = A(0x2ac5db8), A(0x2ac5dbc), A(0x537e3d8)
def setwh(w, h): mu.mem_write(BASE + RW, struct.pack('<f', w)); mu.mem_write(BASE + RH, struct.pack('<f', h))
setwh(W, Hh)
FN = {0: (A(0x22f308), 0xa0), 1: (A(0x24f004), 0x70), 2: (A(0x24b4a4), 0x60)}; SC = A(0x24b4a4)
GD = {'w': 40.0, 'h': 40.0}
def fl(uc, v): uc.reg_write(UC_ARM64_REG_Q0, int.from_bytes(struct.pack('<f', v) + b'\0' * 12, 'little'))
def stub(addr, fn): mu.hook_add(UC_HOOK_CODE, lambda uc, a, s, ud: (fn(uc), uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_X30))), begin=BASE + addr, end=BASE + addr)
stub(A(0x24f6b4), lambda uc: fl(uc, GD['w'])); stub(A(0x24f6d8), lambda uc: fl(uc, GD['h']))
def run(kind, lr, x, y, col=0xffffffff, gid=0x1d7):
    fn, frame = FN[kind]; sp0 = STK + 0x8000; mu.reg_write(UC_ARM64_REG_SP, sp0)
    args = [gid, col, 7 if kind == 0 else 0x2000, 8, 9, 10, 11, 12]
    for i, a in enumerate(args): mu.reg_write(UC_ARM64_REG_X0 + i, a)
    for i, v in enumerate((x, y, 3.0, 4.0)): mu.reg_write(UC_ARM64_REG_Q0 + i, int.from_bytes(struct.pack('<f', v) + b'\0' * 12, 'little'))
    mu.reg_write(UC_ARM64_REG_X30, BASE + lr); done = {}
    def at(uc, a, sz, ud):
        done['pc'] = a - BASE; done['x'] = [uc.reg_read(UC_ARM64_REG_X0 + i) for i in range(8)]; done['sp'] = uc.reg_read(UC_ARM64_REG_SP)
        done['s'] = [struct.unpack('<f', uc.reg_read(UC_ARM64_REG_Q0 + i).to_bytes(16, 'little')[:4])[0] for i in range(4)]; uc.emu_stop()
    h1 = mu.hook_add(UC_HOOK_CODE, at, begin=BASE + fn + 4, end=BASE + fn + 4); h2 = mu.hook_add(UC_HOOK_CODE, at, begin=BASE + SC + 4, end=BASE + SC + 4)
    mu.emu_start(BASE + fn, 0, count=5000); mu.hook_del(h1); mu.hook_del(h2)
    assert done, 'neither function + 4 nor the scaled glyph draw + 4 was reached'
    assert done['sp'] == sp0 - (frame if done['pc'] == fn + 4 else 0x60) and done['x'][:2] == args[:2] and done['x'][2:] == args[2:], done
    return done
near = lambda a, b: abs(a - b) < 0.01
cx = 2340.0 - 85.0
# stars: the loop draws 6 stars left to right per frame (stock x = 262 + 38 i); they are counted, not located by x: 1.5x, step 57, right aligned; glyph calls continue in the scaled glyph draw, the scaled branch just gets the rectangle
STARS = [A(0x2013f4), A(0x2014ac)]
for frame_no in range(2):                                                    # the second frame starts again at star 0 (smaller x)
    for i in range(6):
        x1 = 2340.0 - (5 - i) * 57.0
        d = run(1, STARS[i % 2], 262.0 + 38.0 * i, 30.0); assert d['pc'] == SC + 4
        assert all(near(a, b) for a, b in zip(d['s'], (x1 - 60.0, 24.0, x1, 84.0))), (frame_no, i, d['s'])
for i in range(6):                                                           # the scaled branch of the loop (x is not the stock x here)
    x1 = 2340.0 - (5 - i) * 57.0
    d = run(2, A(0x2013b4), 300.0 + 41.0 * i, 12.0); assert d['pc'] == SC + 4 and all(near(a, b) for a, b in zip(d['s'], (x1 - 60.0, 24.0, x1, 84.0))), (i, d['s'])
d = run(2, A(0x2013b4), 300.0, 12.0, gid=0x1c2); assert d['s'][:2] == [300.0, 12.0]       # another glyph from the same call site is left alone
# icon: 100 x 60 glyph fitted into 170 x 115, right aligned
GD.update(w=100.0, h=60.0); d = run(1, A(0x20e7b8), 2079.0, 27.0, gid=0x1c2)
assert d['pc'] == SC + 4 and all(near(a, b) for a, b in zip(d['s'], (2170.0, 136.5, 2340.0, 238.5))), d['s']
# text: ammo (3 sites), name (2), money (2)
for lr, ex, ey in ((A(0x20e2b8), cx - 67, 78), (A(0x20e298), cx - 67, 78), (A(0x20e7f0), cx - 64, 81), (A(0x20e730), cx - 147, 240), (A(0x20e620), cx - 147, 242)):
    d = run(0, lr, 2065.0, 110.0); assert d['pc'] == FN[0][0] + 4 and near(d['s'][0], ex) and near(d['s'][1], ey) and d['s'][2:] == [3.0, 4.0], (hex(lr), d['s'])
for lr, dx in ((A(0x2a3a24), 0), (A(0x2a3a08), 0)):
    d = run(0, lr, 2282.0, 148.0); assert d['pc'] == FN[0][0] + 4 and near(d['s'][0], 2282.0) and near(d['s'][1], 253.0), d['s']
# nothing else
d = run(0, 0x2e0000, 2158.0, 63.0); assert d['s'][:2] == [2158.0, 63.0]                                           # an unlisted call site
d = run(0, 0x5380100, 2158.0, 63.0); assert d['s'][:2] == [2158.0, 63.0]                                          # a call from the patch cave
mu.mem_write(BASE + INVEH, b'\x01'); d = run(1, A(0x20e7b8), 2079.0, 27.0, gid=0x1c2); assert d['pc'] == FN[1][0] + 4 and d['s'][:2] == [2079.0, 27.0]   # in a vehicle
mu.mem_write(BASE + INVEH, b'\0'); setwh(100.0, 100.0); d = run(0, A(0x20e7f0), 2161.0, 66.0); assert d['s'][:2] == [2161.0, 66.0]      # bad screen size
setwh(1200.0, 540.0); d = run(0, A(0x2a3a24), 1141.0, 74.0); assert near(d['s'][1], 74.0 + 52.5), d['s']               # follows the resolution (half size)
print('ok: HUD layout (%s): 6 stars 1.5x top-right (counted per frame, both branches), one big weapon icon, ammo / name / money restacked, other slots skipped' % ('3.0.6' if V306 else '3.0.5'))

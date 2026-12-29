#!/usr/bin/env python3
"""Unicorn test of the weapon wheel in tools/hud/hud.c on the real patched lib (after the whole patch chain).
usage: [P3_VCODE=25] test_wheel.py <patched split_config.arm64_v8a.apk>      (P3_VCODE=25 for a v3.0.6 lib, addresses come from tools/port/map306.json)
Game functions are python stubs (hooked at their entry): the previous hook, the glyph / text draws, glyph size, text width, phrase lookup, ammo, equip, click.
Checks: nothing happens without a hold; a hold of 350 ms in the top-right weapon area opens the wheel (no slow motion, owned weapons from the ammo getter);
dragging selects the slot (octants around the screen centre, slot 0 on top, clockwise); releasing equips that weapon with the game's equip call, restores the speed
and eats the tap; the wheel never opens in a vehicle or while paused, and closes (no equip, speed restored) when one of those becomes true."""
import io, json, os, struct, sys, zipfile
from unicorn import *
from unicorn.arm64_const import *
from elftools.elf.elffile import ELFFile
H = os.path.dirname(os.path.abspath(__file__)); R = os.path.join(H, '..', '..')
V306 = os.environ.get('P3_VCODE', '') == '25'
MAP = {int(k, 16): int(v[0], 16) for k, v in json.load(open(os.path.join(R, 'tools', 'port', 'map306.json'))).items()} if V306 else {}
if V306: MAP.update({int(k, 16): int(v, 16) for k, v in json.load(open(os.path.join(R, 'tools', 'port', 'sites306.json'))).items()})
A = lambda x: MAP.get(x, x) if V306 else x
meta = json.load(open(os.path.join(R, 'assets', 'hud_images_306.json' if V306 else 'hud_images.json'))); sym = meta['sym']
lib = zipfile.ZipFile(sys.argv[1]).read('lib/arm64-v8a/libpayback3.so')
e = ELFFile(io.BytesIO(lib))
mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
BASE = 0x10000000; mu.mem_map(BASE, 0x6000000)
for s in e.iter_segments():
    if s['p_type'] == 'PT_LOAD':
        mu.mem_write(BASE + s['p_vaddr'], lib[s['p_offset']:s['p_offset'] + s['p_filesz']])
STK = 0x20000000; mu.mem_map(STK, 0x10000); HEAP = 0x30000000; mu.mem_map(HEAP, 0x10000)
def w32(a): return struct.unpack('<I', bytes(mu.mem_read(BASE + a, 4)))[0]
def tgt(a):
    i = w32(a); o = i & 0x3ffffff
    if o & 0x2000000: o -= 0x4000000
    return a + o * 4
hook_a = tgt(A(0x201210)); assert hook_a >= 0x5380000, 'hud hook is not in the cave'
STUB = 0x5300000 - 0x100
mu.mem_write(BASE + STUB, struct.pack('<I', 0xd65f03c0))
def wr32(a, v): mu.mem_write(BASE + a, struct.pack('<I', v))
wr32(hook_a + (sym['cfg_prev_a'] - sym['hook_a']), STUB)
def wf(a, v): mu.mem_write(BASE + a, struct.pack('<f', v))
def wi(a, v): mu.mem_write(BASE + a, struct.pack('<i', v))
def ri(a): return struct.unpack('<i', bytes(mu.mem_read(BASE + a, 4)))[0]
def rf(a): return struct.unpack('<f', bytes(mu.mem_read(BASE + a, 4)))[0]
W, Hh = 2000.0, 1000.0
RW, RH, PAUSE, INVEH, SLOT, PEDTAB, PEDS = (A(x) for x in (0x2ac5db8, 0x2ac5dbc, 0x2f54645, 0x537e3d8, 0x2faeb70, 0x2fb2d40, 0x2faed38))
TX, TY, TS, WH = A(0x5d6570), A(0x5d6574), A(0x5e1854), A(0x537e5c0)
F_ACT, F_SX, F_SY, F_CX, F_CY = (A(x) for x in (0x5e2ca0, 0x5e2bec, 0x5e2c3c, 0x5e2b4c, 0x5e2b9c))
wf(RW, W); wf(RH, Hh); wi(TX, -1); wi(TY, -1); wf(TS, 1.0); mu.mem_write(BASE + PAUSE, b'\0'); mu.mem_write(BASE + INVEH, b'\0')
# the UI atlas references: Scope glyph entry (plain pixel/2048 UVs) and the pause glyph entry, as the HUD image code reads them
TABLE = A(0x2f99e44)
def glyph(i, w, h, u0, v0, u1, v1): mu.mem_write(BASE + TABLE + 28 * i, struct.pack('<fffffff', 0.0, u0, v0, u1, v1, w, h))
glyph(0x1a2, 100.0, 100.0, 0.1, 0.1, 0.2, 0.2); glyph(0x2a2, 135.0, 135.0, 1190 / 2048, 1692 / 2048, (1190 + 135) / 2048, (1692 + 135) / 2048)
# local ped
mu.mem_write(BASE + SLOT, struct.pack('<i', 0)); ent = PEDTAB
mu.mem_write(BASE + ent + 0xc0, struct.pack('<H', 5)); mu.mem_write(BASE + ent + 0xc2, struct.pack('<H', 0xffff))
ped = HEAP + 0x1000
mu.mem_write(BASE + PEDS + 5 * 8, struct.pack('<Q', ped)); mu.mem_write(ped + 0x18, struct.pack('<Q', HEAP + 0x4000)); mu.mem_write(HEAP + 0x4000 + 0x41, b'\x01')
mu.mem_write(ped + 0x604, struct.pack('<i', 0))            # holds weapon 0
mu.mem_write(HEAP + 0x5000, b'Pistol\0')
AMMO_OK = {0: 1, 0xd: 12, 5: 30, 2: 7, 3: 9}               # owned weapon ids -> ammo; everything else 0
calls = {'draw': 0, 'sc': 0, 'text': [], 'equip': [], 'uv': []}; now = [0]
def ret(uc): uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_X30))
def stub(addr, fn): mu.hook_add(UC_HOOK_CODE, lambda uc, a, s, ud: (fn(uc), ret(uc)), begin=BASE + addr, end=BASE + addr)
def fl(uc, v): uc.reg_write(UC_ARM64_REG_Q0, int.from_bytes(struct.pack('<f', v) + b'\0' * 12, 'little'))
stub(A(0x24f004), lambda uc: (calls.__setitem__('draw', calls['draw'] + 1), calls['uv'].append(struct.unpack('<7f', bytes(mu.mem_read(BASE + TABLE + 28 * 0x1a2, 28))))))
stub(A(0x24b4a4), lambda uc: calls.__setitem__('sc', calls['sc'] + 1))
stub(A(0x24f6b4), lambda uc: fl(uc, 64.0)); stub(A(0x24f6d8), lambda uc: fl(uc, 64.0)); stub(A(0x22eb58), lambda uc: fl(uc, 100.0))
stub(A(0x22f308), lambda uc: calls['text'].append(bytes(uc.mem_read(uc.reg_read(UC_ARM64_REG_X1), 8)).split(b'\0')[0]))
stub(A(0x2ffd64), lambda uc: uc.reg_write(UC_ARM64_REG_X0, HEAP + 0x5000))
stub(A(0x267ba8), lambda uc: uc.reg_write(UC_ARM64_REG_X0, AMMO_OK.get(uc.reg_read(UC_ARM64_REG_X1) & 0xffffffff, 0)))
stub(A(0x27e54c), lambda uc: calls['equip'].append((uc.reg_read(UC_ARM64_REG_X0), uc.reg_read(UC_ARM64_REG_X1) & 0xffffffff)))
stub(A(0x1caa50), lambda uc: None)
PIPE = bytearray()
def intr(uc, no, ud):
    n = uc.reg_read(UC_ARM64_REG_X8); a0, a1, a2 = (uc.reg_read(UC_ARM64_REG_X0 + i) for i in range(3)); r = 0
    if n == 59: uc.mem_write(a0, struct.pack('<ii', 3, 4))
    elif n == 64:
        try: PIPE.extend(uc.mem_read(a1, a2)); r = a2
        except UcError: r = (-14) & 0xffffffffffffffff
    elif n == 63:
        k = bytes(PIPE[:a2]); del PIPE[:a2]; uc.mem_write(a1, k); r = len(k)
    elif n == 113: uc.mem_write(a1, struct.pack('<qq', now[0] // 1000000, (now[0] % 1000000) * 1000))
    else: raise AssertionError('syscall %d' % n)
    uc.reg_write(UC_ARM64_REG_X0, r)
mu.hook_add(UC_HOOK_INTR, intr)
def call():
    for i, a in enumerate((0x1a2, 0xffffffff)): mu.reg_write(UC_ARM64_REG_X0 + i, a)
    mu.reg_write(UC_ARM64_REG_SP, STK + 0x8000); mu.reg_write(UC_ARM64_REG_X30, BASE + STUB + 0x80)
    mu.mem_write(BASE + STUB + 0x80, struct.pack('<I', 0xd4200000))
    h = mu.hook_add(UC_HOOK_CODE, lambda uc, a, sz, ud: uc.emu_stop(), begin=BASE + STUB + 0x80, end=BASE + STUB + 0x84)
    mu.emu_start(BASE + hook_a, BASE + STUB + 0x80, count=200000); mu.hook_del(h)
def finger(i, down, sx=0, sy=0, cx=0, cy=0):
    mu.mem_write(BASE + F_ACT + i, bytes([down]))
    for base_, v in ((F_SX, sx), (F_SY, sy), (F_CX, cx), (F_CY, cy)): wi(base_ + 4 * i, v)
state = lambda off: ri(WH + off)
OPEN, FING, SEL, N = 0x10, 0x14, 0x18, 0x20      # Wheel { u64 t0; u64 ped; int open, fing, sel, rfd, wfd, n; ... }
# 1. nothing without a finger
call(); assert state(OPEN) == 0
# 2. a finger in the weapon area: not yet open before the hold time, open after 350 ms
finger(0, 1, 1800, 100, 1800, 100); now[0] = 1000000; call(); assert state(OPEN) == 0
now[0] = 1200000; call(); assert state(OPEN) == 0
now[0] = 1400000; call(); assert state(OPEN) == 1 and state(FING) == 0 and state(N) == 5, (state(OPEN), state(N))
assert abs(rf(TS) - 1.0) < 1e-6   # the game's world step multiplier is never written (slow motion removed)
# 3. drag to the right of the screen centre -> slot 2 (the third owned weapon), draws: 4 ring quarters + 1 wedge, 5 icons, name + ammo texts
calls['draw'] = calls['sc'] = 0; calls['text'].clear()
finger(0, 1, 1800, 100, 1300, 500); call(); assert state(SEL) == 2, state(SEL)
assert calls['draw'] >= 5 and calls['sc'] == 5, calls
# the ring is a quarter drawn 4 times mirrored: they must meet on the centre lines with the same texture coordinates (a mismatch / transparent padding shows as a seam)
tr, tl, br, bl = calls['uv'][-5:-1]      # (yoff, u0, v0, u1, v1, w, h)
assert tr[1] < tr[3] and tl[1] > tl[3] and tr[1] == tl[3] and br[1] == bl[3] and tr[4] == br[2] and tl[4] == bl[2], (tr, tl, br, bl)
assert calls['text'][:1] == [b'Pistol'], calls['text']
# straight up = slot 0, down-left = slot 5, centre = none
finger(0, 1, 1800, 100, 1000, 100); call(); assert state(SEL) == 0
finger(0, 1, 1800, 100, 800, 800); call(); assert state(SEL) == -1      # down-left = slot 5, but only 5 weapons are owned
finger(0, 1, 1800, 100, 1000, 500); call(); assert state(SEL) == -1
# 4. release on slot 2 (weapon 5): equip(ped, 5), speed back to 1.0, tap eaten
finger(0, 1, 1800, 100, 1300, 500); call(); wi(TX, 1234)
finger(0, 0); call()
assert calls['equip'] == [(ped, 5)], calls['equip']
assert state(OPEN) == 0 and ri(TX) == -1
# 5. same weapon again: no second equip call
mu.mem_write(ped + 0x604, struct.pack('<i', 5)); now[0] = 3000000
finger(0, 1, 1800, 100, 1800, 100); call(); now[0] = 3400000; call(); assert state(OPEN) == 1
finger(0, 1, 1800, 100, 1300, 500); call(); finger(0, 0); call(); assert calls['equip'] == [(ped, 5)]
# 6. in a vehicle / paused: never opens, an open wheel closes without equipping
now[0] = 5000000; mu.mem_write(BASE + INVEH, b'\x01'); finger(0, 1, 1800, 100, 1800, 100); call(); now[0] = 5500000; call(); assert state(OPEN) == 0
mu.mem_write(BASE + INVEH, b'\0'); now[0] = 6000000; call(); now[0] = 6400000; call(); assert state(OPEN) == 1
finger(0, 1, 1800, 100, 1300, 500); call(); mu.mem_write(BASE + PAUSE, b'\x01'); call()
assert state(OPEN) == 0 and calls['equip'] == [(ped, 5)]
# 7. a finger that starts outside the weapon area, or moves a lot before the hold ends, never opens it
mu.mem_write(BASE + PAUSE, b'\0'); finger(0, 0); call(); now[0] = 7000000
finger(1, 1, 900, 500, 900, 500); call(); now[0] = 7600000; call(); assert state(OPEN) == 0
finger(1, 0); now[0] = 8000000; finger(2, 1, 1800, 100, 1800, 100); call(); now[0] = 8400000; finger(2, 1, 1800, 100, 1500, 300); call(); assert state(OPEN) == 0
print('ok: weapon wheel (%s): hold opens (no slow motion), octant selection, equip on release, closes in vehicle / pause' % ('3.0.6' if V306 else '3.0.5'))

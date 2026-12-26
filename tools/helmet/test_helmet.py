#!/usr/bin/env python3
"""Unicorn test of tools/helmet/helmet.c on the real patched lib (after the whole patch chain). usage: test_helmet.py <patched split_config.arm64_v8a.apk>
Stubs: previous hooks / TEXT / CLICK / GLYPH draw are `ret`, glyph width and height return 16.0. Checks: tap toggles, health loss is partly given back, off when the in-vehicle flag is clear."""
import json, os, struct, sys, zipfile
from unicorn import *
from unicorn.arm64_const import *
H = os.path.dirname(os.path.abspath(__file__)); A = os.path.join(H, '..', '..', 'assets')
meta = json.load(open(A + '/helmet.json')); sym = meta['sym']
lib = zipfile.ZipFile(sys.argv[1]).read('lib/arm64-v8a/libpayback3.so')
from elftools.elf.elffile import ELFFile
import io
e = ELFFile(io.BytesIO(lib))
mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
BASE = 0x10000000; SPAN = 0x6000000
mu.mem_map(BASE, SPAN)
for s in e.iter_segments():
    if s['p_type'] == 'PT_LOAD':
        mu.mem_write(BASE + s['p_vaddr'], lib[s['p_offset']:s['p_offset'] + s['p_filesz']])
STK = 0x20000000; mu.mem_map(STK, 0x10000); HEAP = 0x30000000; mu.mem_map(HEAP, 0x10000)
cave = 0x5380000
code = None
# find hook addresses: cave blob start = where cfg_vaddr value points
cv = struct.unpack_from('<I', lib, 0)  # placeholder
# locate by reading hook site words
def w(a): return struct.unpack('<I', bytes(mu.mem_read(BASE + a, 4)))[0]
def tgt(a):
    i = w(a); o = i & 0x3ffffff
    if o & 0x2000000: o -= 0x4000000
    return a + o * 4
hud, tick = tgt(0x215230), tgt(0x329ea4)
STUB = 0x5300000 - 0x100
mu.mem_write(BASE + STUB, struct.pack('<I', 0xd65f03c0))     # ret
# patch the chain pointers and the game functions to stubs
def wr32(a, v): mu.mem_write(BASE + a, struct.pack('<I', v))
blob_base = hud
cfg = blob_base + sym['cfg_next_hud']; assert struct.unpack('<I', bytes(mu.mem_read(BASE + cfg, 4)))[0] >= cave
wr32(cfg, STUB); wr32(blob_base + sym['cfg_next_tick'], STUB)
mu.mem_write(BASE + 0x3513bc, struct.pack('<II', 0x52801780, 0xd65f03c0)); mu.mem_write(BASE + 0x35181c, struct.pack('<II', 0x528001a0, 0xd65f03c0))   # diag build: seat = 0xbc, clip = 13
for fn in (0x22f308, 0x1caa50, 0x24f004): mu.mem_write(BASE + fn, struct.pack('<I', 0xd65f03c0))
for fn in (0x24f6b4, 0x24f6d8): mu.mem_write(BASE + fn, struct.pack('<II', 0x1e261000, 0xd65f03c0))   # fmov s0,#16.0 ; ret   (glyph width / height stubs)
def wf(a, v): mu.mem_write(BASE + a, struct.pack('<f', v))
def wi(a, v): mu.mem_write(BASE + a, struct.pack('<i', v))
wf(0x2ac5db8, 2000.0); wf(0x2ac5dbc, 1000.0); wi(0x5d6570, -1); wi(0x5d6574, -1)
mu.mem_write(BASE + 0x2f54645, b'\0')
slot = 0; wi(0x2faeb70, slot)
ent = 0x2fb2d40; mu.mem_write(BASE + ent + 0xc0, struct.pack('<H', 5)); mu.mem_write(BASE + ent + 0xc2, struct.pack('<H', 6))
ped = HEAP + 0x1000
mu.mem_write(BASE + 0x2faed38 + 5 * 8, struct.pack('<Q', ped))   # NB: runtime check wants a pointer < 2^47 and 8-aligned; HEAP is fine
mu.mem_write(ped + 0x600, struct.pack('<h', 100))
mu.mem_write(HEAP + 0x2000 + 0x18, struct.pack('<Q', HEAP + 0x3000))   # veh+0x18 -> type info
mu.mem_write(HEAP + 0x3000 + 0x4a0, b'\x07'); mu.mem_write(HEAP + 0x3000 + 0x4b6, b'\x01'); mu.mem_write(HEAP + 0x3000 + 0x41, b'\x00')
mu.mem_write(BASE + 0x2faed38 + 6 * 8, struct.pack('<Q', HEAP + 0x2000))
mu.mem_write(ped + 0x18, struct.pack('<Q', HEAP + 0x4000)); mu.mem_write(HEAP + 0x4000 + 0x41, b'\x01')   # ped type byte 1
drive = lambda v: mu.mem_write(BASE + 0x537e3d8, bytes([v]))
# on foot first: the hook learns the ped object id (c0 = 5), then the player is driving and c0 points at the vehicle (object 6)
mu.mem_write(BASE + ent + 0xc0, struct.pack('<H', 5)); drive(0)

PIPE = bytearray()
def intr(uc, no, ud):
    n = uc.reg_read(UC_ARM64_REG_X8); a0, a1, a2 = (uc.reg_read(UC_ARM64_REG_X0 + i) for i in range(3))
    r = 0
    if n == 59: uc.mem_write(a0, struct.pack('<ii', 3, 4))
    elif n == 64:
        try: PIPE.extend(uc.mem_read(a1, a2)); r = a2
        except UcError: r = (-14) & 0xffffffffffffffff
    elif n == 63:
        k = bytes(PIPE[:a2]); del PIPE[:a2]; uc.mem_write(a1, k); r = len(k)
    else: raise AssertionError('syscall %d' % n)
    uc.reg_write(UC_ARM64_REG_X0, r)
mu.hook_add(UC_HOOK_INTR, intr)
def call(addr, *args):
    for i, a in enumerate(args): mu.reg_write(UC_ARM64_REG_X0 + i, a)
    mu.reg_write(UC_ARM64_REG_SP, STK + 0x8000); mu.reg_write(UC_ARM64_REG_X30, BASE + STUB + 0x80)
    mu.mem_write(BASE + STUB + 0x80, struct.pack('<I', 0xd4200000))   # brk -> stop
    def hook(uc, a, sz, ud): uc.emu_stop()
    h = mu.hook_add(UC_HOOK_CODE, hook, begin=BASE + STUB + 0x80, end=BASE + STUB + 0x84)
    mu.emu_start(BASE + addr, BASE + STUB + 0x80, count=20000); mu.hook_del(h)
    return mu.reg_read(UC_ARM64_REG_X0)
on = lambda: struct.unpack('<I', bytes(mu.mem_read(BASE + 0x537e558, 4)))[0]
hp = lambda: struct.unpack('<h', bytes(mu.mem_read(ped + 0x600, 2)))[0]
VEH = HEAP + 0x2000
call(hud, VEH, 0); assert on() == 0
mu.mem_write(BASE + ent + 0xc0, struct.pack('<H', 6)); drive(1)
# tap on the button: x = 2000*0.9488 = 1897, y = 1000*0.343 = 343, size 16 x 16 (stub)
wi(0x5d6570, 1900); wi(0x5d6574, 350); call(hud, VEH, 0); assert on() == 1, on(); assert struct.unpack('<i', bytes(mu.mem_read(BASE + 0x5d6570, 4)))[0] == -1
call(hud, VEH, 0); assert hp() == 100
mu.mem_write(ped + 0x600, struct.pack('<h', 80)); call(hud, VEH, 0)       # lost 20 -> give back 5 (1/4)
assert hp() == 85, hp()
mu.mem_write(ped + 0x600, struct.pack('<h', 0)); call(hud, VEH, 0); assert hp() == 0     # death is not undone
call(tick); assert on() == 1
drive(0); call(tick); assert on() == 0          # got off: helmet off
drive(1); call(hud, VEH, 0); assert on() == 0
drive(0); wi(0x5d6570, 1900); wi(0x5d6574, 350); call(hud, VEH, 0); assert on() == 0   # on foot: no button, tap ignored
drive(1)
wi(0x5d6570, 5); wi(0x5d6574, 5); call(hud, VEH, 0); assert on() == 0
drive(0); wi(0x5d6570, 1900); wi(0x5d6574, 350); call(hud, VEH, 0); assert on() == 0
# a car (type info +0x4a0 == 0) gets no button and no helmet
mu.mem_write(HEAP + 0x3000 + 0x4a0, b'\x00'); drive(1); wi(0x5d6570, 1900); wi(0x5d6574, 350); call(hud, VEH, 0); assert on() == 0
mu.mem_write(HEAP + 0x3000 + 0x4a0, b'\x07'); call(hud, VEH, 0); assert on() == 1      # the tap toggles again on a bike
print('helmet test OK')

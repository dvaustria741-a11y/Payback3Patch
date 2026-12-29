#!/usr/bin/env python3
"""Unicorn test of tools/helmet/helmet.c on the real patched lib (after the whole patch chain). usage: test_helmet.py <patched split_config.arm64_v8a.apk>
Stubs: previous hooks / TEXT / CLICK / GLYPH draw are `ret`, glyph width and height return 16.0. Checks: tap toggles, health loss is partly given back, off when the in-vehicle flag is clear."""
import struct, zipfile
import json, os, re, sys
if os.environ.get('P3_VCODE') == '25' and not os.environ.get('_P3_MAPPED'):
    # v3.0.6: run this very test with every 3.0.5 address literal replaced by its 3.0.6 value (tools/port/map306.json + sites306.json), like tools/port/build306.py does for the blobs
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'port')
    M = {int(k, 16): int(v[0], 16) for k, v in json.load(open(os.path.join(root, 'map306.json'))).items() if v[0]}
    M.update({int(k, 16): int(v, 16) for k, v in json.load(open(os.path.join(root, 'sites306.json'))).items()})
    src = re.sub(r'0x([0-9a-fA-F]{6,8})(?![0-9a-fA-F])', lambda m: '0x%x' % M.get(int(m.group(1), 16), int(m.group(1), 16)), open(__file__).read())
    os.environ['_P3_MAPPED'] = '1'; exec(compile(src, __file__, 'exec'), {'__name__': '__main__', '__file__': __file__}); sys.exit(0)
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
mu.mem_write(BASE + STUB + 8, struct.pack('<II', 0x52800000, 0xd65f03c0))      # mov w0,#0 ; ret : the real moving-jump builder says 'no'
assert struct.unpack('<I', bytes(mu.mem_read(BASE + blob_base + sym['cfg_next_anim'], 4)))[0] == 0x364adc, 'cfg_next_anim'
wr32(blob_base + sym['cfg_next_anim'], STUB + 8)
anim = blob_base + sym['hook_anim']
assert tgt(0x127314) == anim, 'anim site not hooked'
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
def drive(v):          # 1 = riding (the player entry's c0 is the vehicle's pool slot 6), 0 = on foot (c0 is the ped's slot 5)
    mu.mem_write(BASE + 0x537e3d8, bytes([v])); mu.mem_write(BASE + ent + 0xc0, struct.pack('<H', 6 if v else 5))
# on foot first: the hook learns the ped object id (c0 = 5), then the player is driving and c0 points at the vehicle (object 6)
drive(0)

PIPE = bytearray(); NOW = [1000]   # ms, advanced by the test
def intr(uc, no, ud):
    n = uc.reg_read(UC_ARM64_REG_X8); a0, a1, a2 = (uc.reg_read(UC_ARM64_REG_X0 + i) for i in range(3))
    r = 0
    if n == 59: uc.mem_write(a0, struct.pack('<ii', 3, 4))
    elif n == 64:
        try: PIPE.extend(uc.mem_read(a1, a2)); r = a2
        except UcError: r = (-14) & 0xffffffffffffffff
    elif n == 113:
        uc.mem_write(a1, struct.pack('<qq', NOW[0] // 1000, (NOW[0] % 1000) * 1000000))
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
drive(1)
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
# mounting: the flag is still 0 while c0 already is the vehicle's slot (6): the vehicle (type byte 0) must not be taken for the ped
st0 = bytes(mu.mem_read(BASE + 0x537e558 + 24, 4))      # pedid
mu.mem_write(BASE + 0x537e3d8, b'\x00'); mu.mem_write(BASE + ent + 0xc0, struct.pack('<H', 6)); call(hud, VEH, 0)
assert bytes(mu.mem_read(BASE + 0x537e558 + 24, 4)) == st0, 'pedid learned from the vehicle'
drive(1)
# game loaded already on the bike: no ped id known, the rider is found through ped+0x648 == the bike's object
mu.mem_write(BASE + 0x537e558 + 24, struct.pack('<I', 0)); mu.mem_write(ped + 0x648, struct.pack('<Q', HEAP + 0x2000)); drive(1)
assert struct.unpack('<I', bytes(mu.mem_read(BASE + 0x537e558 + 24, 4)))[0] == 0
call(hud, VEH, 0)
assert struct.unpack('<I', bytes(mu.mem_read(BASE + 0x537e558 + 24, 4)))[0] == 6, 'rider not found'      # ped object id 5 -> pedid 6
# the same ped must also be found by hook_anim alone (state pedid 0, rider 0): ped.+0xa6c (seat) = 0
mu.mem_write(ped + 0xa6c, b'\x00')
# put-on animation: the player's ped learned on foot is HEAP+0x1000; seat clip (type info +0x4a2) 27 = first block
fl = lambda a: struct.unpack('<f', bytes(mu.mem_read(a, 4)))[0]
PH, WT = HEAP + 0x5000, HEAP + 0x5004
def anim_call(ped_ptr):
    mu.mem_write(PH, struct.pack('<ff', -1.0, -1.0)); return call(anim, ped_ptr, PH, WT) & 0xff
if not on(): wi(0x5d6570, 1900); wi(0x5d6574, 350); call(hud, VEH, 0); wi(0x5d6570, -1); wi(0x5d6574, -1)      # helmet on before the animation checks
NOW[0] += 5000; anim_call(ped)                                              # let any running animation expire
mu.mem_write(HEAP + 0x3000 + 0x4a2, b'\x1b')                       # seat clip 27
drive(1); wi(0x5d6570, -1); wi(0x5d6574, -1); NOW[0] = 5000
mu.mem_write(ped + 0x600, struct.pack('<h', 100)); call(hud, VEH, 0)       # helmet is on from the last tap: switch off first
wi(0x5d6570, 1900); wi(0x5d6574, 350); call(hud, VEH, 0)                   # tap: toggles, starts the animation (on -> off here)
assert anim_call(ped) == 1 and fl(WT) == 1.0, 'animation did not start'
ph0 = fl(PH); NOW[0] = 5000 + 450; assert anim_call(ped) == 1; ph1 = fl(PH)
# taking it off plays the block backwards: phase falls from the last frame of block 0 towards its first frame (9 + 23 = 32 -> 9)
assert abs(ph0 - (9 + 23) / 8) < 0.01 and abs(ph1 - (9 + 23 / 2) / 8) < 0.1 and ph1 < ph0, (ph0, ph1)
assert anim_call(HEAP + 0x6000) == 0                                       # another ped: the real builder (stub says no)
NOW[0] = 5000 + 950; assert anim_call(ped) == 0                            # finished
# put it on again: forwards, from frame 9
wi(0x5d6570, 1900); wi(0x5d6574, 350); call(hud, VEH, 0); assert on() == 1
NOW[0] = 7000; call(hud, VEH, 0); wi(0x5d6570, -1); wi(0x5d6574, -1)
wi(0x5d6570, 1900); wi(0x5d6574, 350); call(hud, VEH, 0); wi(0x5d6570, 1900); wi(0x5d6574, 350)
# other bikes (clip not 27 / 28) get no animation; leaving the bike cancels it
mu.mem_write(HEAP + 0x3000 + 0x4a2, b'\x0d'); NOW[0] = 9000; call(hud, VEH, 0)
assert anim_call(ped) == 0
mu.mem_write(HEAP + 0x3000 + 0x4a2, b'\x1c'); wi(0x5d6570, 1900); wi(0x5d6574, 350); call(hud, VEH, 0)
assert anim_call(ped) == 1 and 33 / 8 - 0.01 <= fl(PH) <= (33 + 23) / 8 + 0.01, fl(PH)      # clip 28 = second block
# the rider is found by hook_anim alone (its pool slot is not known / not in the table): hud sees the bike, the anim builder shows the ped
mu.mem_write(BASE + 0x2faed38 + 5 * 8, struct.pack('<Q', 0)); mu.mem_write(BASE + 0x537e558 + 24, struct.pack('<I', 0))
drive(1); mu.mem_write(HEAP + 0x3000 + 0x4a2, b'\x1b'); wi(0x5d6570, -1); wi(0x5d6574, -1); NOW[0] = 30000
mu.mem_write(BASE + 0x537e558 + 8, struct.pack('<Q', 0))      # no stale state
call(hud, VEH, 0); anim_call(ped)
wi(0x5d6570, 1900); wi(0x5d6574, 350); call(hud, VEH, 0)
assert anim_call(ped) == 1, 'animation for a rider found by hook_anim'
mu.mem_write(BASE + 0x2faed38 + 5 * 8, struct.pack('<Q', ped))
drive(0); call(hud, VEH, 0); assert anim_call(ped) == 0                    # off the bike: animation cancelled
print('helmet test OK')

#!/usr/bin/env python3
"""Emulation test (unicorn) of assets/climb_code.bin: stub world (floor y=0 + a wall box), stub ray function, fake ped. Checks trigger, path, anim hook, abort, no register clobber.
Only checks the code logic; the real ray function / physics are not emulated. usage: test_climb.py [wall_height]"""
import json, os, struct, sys
from unicorn import *; from unicorn.arm64_const import *
H = os.path.dirname(os.path.abspath(__file__)); A = os.path.join(H, '..', '..', 'assets')
meta = json.load(open(A + '/climb_code.json')); code = bytearray(open(A + '/climb_code.bin', 'rb').read()); sym = meta['sym']
BASE = 0x10000000; AT = BASE + 0x5380000; ST = BASE + 0x537ed00
struct.pack_into('<I', code, sym['cfg_vaddr'], 0x5380000 + sym['cfg_vaddr'])
WALLH = float(sys.argv[1]) if len(sys.argv) > 1 else 1.0
WALL = (-0.5, 0.5, 2.0, 2.5)        # x range 0.. wait: box in x: [-.5,.5] unused; wall occupies z in [WZ0,WZ1], all x
WZ0, WZ1 = 0.6, 2.0
def world_ray(o, d, tmax):
    """first hit of ray with floor y=0 and box z in [WZ0,WZ1], y in [0,WALLH]; returns t, normal"""
    best = (tmax, (0, 1, 0)); 
    if d[1] < -1e-6:
        t = -o[1] / d[1]
        if 0 <= t < best[0] and not (WZ0 <= o[2] + d[2] * t <= WZ1 and WALLH > 0): best = (t, (0, 1, 0))
    if d[1] < -1e-6:
        t = (WALLH - o[1]) / d[1]
        if 0 <= t < best[0] and WZ0 <= o[2] + d[2] * t <= WZ1: best = (t, (0, 1, 0))
    if abs(d[2]) > 1e-6:
        t = (WZ0 - o[2]) / d[2]
        if 0 <= t < best[0] and 0 <= o[1] + d[1] * t <= WALLH: best = (t, (0, 0, -1))
        t = (WZ1 - o[2]) / d[2]
        if 0 <= t < best[0] and 0 <= o[1] + d[1] * t <= WALLH: best = (t, (0, 0, 1))
    return best
mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
mu.mem_map(BASE, 0x6000000 + 0x100000 - 0x100000 if False else 0x5400000)  # lib image
mu.mem_write(AT, bytes(code))
STK = 0x40000000; mu.mem_map(STK, 0x100000); mu.mem_map(0x20000000, 0x10000)
PED = 0x20000000; TRI = 0x20008000; HOOK_RAY = BASE + 0x50eec8; HOOK_ORIG = BASE + 0x364adc
mu.mem_write(HOOK_RAY, struct.pack('<I', 0xd65f03c0)); mu.mem_write(HOOK_ORIG, struct.pack('<I', 0xd65f03c0))
# local-ped tables
mu.mem_write(BASE + 0x2faeb70, struct.pack('<i', 0))
mu.mem_write(BASE + 0x2fb2d40 + 0xc2, struct.pack('<H', 5))
mu.mem_write(BASE + 0x2faed38 + 5 * 8, struct.pack('<Q', PED))
pipe = []
nrays = [0]; logs = []
def hook_code(uc, addr, size, ud):
    if addr == HOOK_RAY:
        o = [struct.unpack('<f', uc.mem_read(uc.reg_read(UC_ARM64_REG_X0) + 4 * i, 4))[0] for i in range(3)]
        d = [struct.unpack('<f', uc.mem_read(uc.reg_read(UC_ARM64_REG_X1) + 4 * i, 4))[0] for i in range(3)]
        s1 = struct.unpack('<f', struct.pack('<Q', uc.reg_read(UC_ARM64_REG_Q1 if False else UC_ARM64_REG_D1) & 0xffffffff)[:4])[0] if False else None
        tmax = struct.unpack('<f', struct.pack('<I', uc.reg_read(UC_ARM64_REG_S1) & 0xffffffff))[0]
        t, n = world_ray(o, d, tmax); nrays[0] += 1
        uc.mem_write(uc.reg_read(UC_ARM64_REG_X2), struct.pack('<Q', TRI)); uc.mem_write(TRI + 4, struct.pack('<3f', *n))
        uc.reg_write(UC_ARM64_REG_S0 if hasattr(__import__('unicorn.arm64_const'), 'x') else UC_ARM64_REG_S0, struct.unpack('<I', struct.pack('<f', t))[0])
def hook_intr(uc, no, ud):
    n = uc.reg_read(UC_ARM64_REG_X8); a = [uc.reg_read(r) for r in (UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2)]
    if n == 59: uc.mem_write(a[0], struct.pack('<ii', 3, 4)); uc.reg_write(UC_ARM64_REG_X0, 0)
    elif n == 64:
        try: pipe.append(bytes(uc.mem_read(a[1], a[2]))); uc.reg_write(UC_ARM64_REG_X0, a[2])
        except UcError: uc.reg_write(UC_ARM64_REG_X0, (1 << 64) - 14)
    elif n == 63: b = pipe.pop(0); uc.mem_write(a[1], b); uc.reg_write(UC_ARM64_REG_X0, len(b))
mu.hook_add(UC_HOOK_CODE, hook_code, begin=HOOK_RAY, end=HOOK_RAY); mu.hook_add(UC_HOOK_INTR, hook_intr)
RAYMAX = [3.0]
# ray stub needs s1 (tmax): read via the float register at call time
def hook_code2(uc, addr, size, ud):
    RAYMAX[0] = struct.unpack('<f', struct.pack('<I', uc.reg_read(UC_ARM64_REG_S1) & 0xffffffff))[0]
# order: hook_code2 added after; make sure tmax read first by re-adding order -> simply compute inside hook_code via S1
def call(fn, regs, ret=True):
    LR = BASE + 0x100; mu.mem_write(LR, struct.pack('<I', 0xd4200000))
    for i in range(31): mu.reg_write(UC_ARM64_REG_X0 + i, 0x1111111100000000 + i) if i not in (29,) else None
    for k, v in regs.items(): mu.reg_write(k, v)
    mu.reg_write(UC_ARM64_REG_SP, STK + 0x80000); mu.reg_write(UC_ARM64_REG_X30, LR)
    mu.reg_write(UC_ARM64_REG_X19, 0xabcdef); mu.reg_write(UC_ARM64_REG_X20, 0x777)
    mu.emu_start(fn, LR, count=200000)
def setf(a, *v): mu.mem_write(a, struct.pack('<%df' % len(v), *v))
def getf(a, n=3): return struct.unpack('<%df' % n, mu.mem_read(a, 4 * n))
mu.mem_write(ST, b'\0' * 0x100)
pos = [0.0, 0.0, 0.0]   # ped position (feet)
mu.mem_write(PED + 0x600, struct.pack('<h', 100))
setf(PED + 0x1cc, *pos)
# tick 0: jump started toward +z
setf(PED + 0x210, 0, 0.0978, 0); mu.mem_write(PED + 0x214, struct.pack('<I', 0x3dc80577)); setf(PED + 0x210, 0.0); mu.mem_write(PED + 0x214, struct.pack('<I', 0x3dc80577))
setf(PED + 0x218, float(os.environ.get("RUNV", "0")))
VEC = STK + 0x1000; setf(VEC, 0, 0, 0.08)    # desired move vector (+z, "x,y,z" order irrelevant: x,z used at +0x4f0/+0x4f8)
setf(VEC, 0.0, 0.0, 0.08); mu.mem_write(VEC + 8, struct.pack('<f', 0.0)); setf(VEC, 0.0, 0.08, 0.0)
# game stores [x1]->+0x4f0 (8 bytes) and [x1+8]->+0x4f8: x,z in words 0 and 2 of the vec -> put z=0.08 in word 2? +0x4f8 is third word
setf(VEC, 0.0, 0.0, 0.08)
def tick():
    call(AT + sym['hook_tick'], {UC_ARM64_REG_X0: PED, UC_ARM64_REG_X1: VEC})
    return list(getf(PED + 0x1cc)), list(getf(PED + 0x210))
st = lambda: struct.unpack('<IIII', mu.mem_read(ST, 16))
mu.mem_write(PED + 0x4c0, struct.pack('<I', 1))
mu.mem_write(PED + 0x214, struct.pack('<f', 0.0)); tick()          # grounded tick before the jump
mu.mem_write(PED + 0x214, struct.pack('<I', 0x3dc80577) if not os.environ.get('AUTO') else struct.pack('<f', 0.0))
vel = None
hang_ticks = [0]
mu.mem_write(PED + 0x604, struct.pack('<i', 5)); mu.mem_write(PED + 0xadc, struct.pack('<i', 5))
path = []; pen = [0.0]; trace = []
for t in range(500):
    p, v = tick()
    mode = st()[0]
    if mode == 2:
        hang_ticks[0] += 1
        if hang_ticks[0] == 120: print('t=%d still hanging (mode 2) after 120 ticks, pos' % t, getf(PED + 0x1cc), 'weapon shown', struct.unpack('<i', mu.mem_read(PED + 0xadc, 4))[0]); mu.mem_write(ST + 60, struct.pack('<I', 1)); print('-> Jump pressed again')
    # physics: next tick position += velocity (while climbing) / gravity otherwise
    if mode:
        np_ = [p[i] + v[i] for i in range(3)]
        mu.mem_write(PED + 0x1cc, struct.pack('<3f', *np_))
    else:
        if t == 0: print('no climb start; rays', nrays[0]); break
        mu.mem_write(PED + 0x214, struct.pack('<f', 0.0)); 
    # anim hook check
    if mode and t % 20 == 1:
        PH = STK + 0x2000; setf(PH, 0.0, 0.0)
        call(AT + sym['hook_anim'], {UC_ARM64_REG_X0: PED, UC_ARM64_REG_X1: PH, UC_ARM64_REG_X2: PH + 4})
        r = mu.reg_read(UC_ARM64_REG_X0)
        w, ph = getf(PH + 4, 1)[0], getf(PH, 1)[0]
        print('t=%3d f=%.1f ped=(%.2f,%.2f,%.2f) clip=%d weight=%.1f frame=%.1f' % (t, struct.unpack('<f', mu.mem_read(ST + 48, 4))[0], *np_, r, w, ph * 8))
    path.append(mode)
    if mode and p[1] < WALLH - 0.35 and p[2] > WZ0 - 0.25: pen[0] = max(pen[0], p[2] - (WZ0 - 0.25))
    if mode: trace.append((t, round(p[2], 2), round(p[1], 2)))
    if t > 0 and not mode: print('trace(t,z,y) every 8:', trace[::8]); print('max wall penetration of the pelvis below the top (m, 0 = none):', round(pen[0], 3)); print('finished at tick', t, 'final pos', getf(PED + 0x1cc), 'vel', getf(PED + 0x210), 'weapon shown', struct.unpack('<i', mu.mem_read(PED + 0xadc, 4))[0]); break
else:
    print('never finished')

# register preservation of hook_tick (x0-x18 and q0-q31 must come back unchanged except x8/x9)
mu.mem_write(ST, b'\0' * 0x100)
call(AT + sym['hook_tick'], {UC_ARM64_REG_X0: PED, UC_ARM64_REG_X1: VEC, UC_ARM64_REG_Q5: 0x1234567890abcdef1122334455667788, UC_ARM64_REG_Q20: 0xdeadbeef})
bad = [i for i in range(0, 19) if i not in (8, 9) and mu.reg_read(UC_ARM64_REG_X0 + i) != (PED if i == 0 else VEC if i == 1 else 0x1111111100000000 + i)]
assert not bad, bad
assert mu.reg_read(UC_ARM64_REG_Q5) == 0x1234567890abcdef1122334455667788 and mu.reg_read(UC_ARM64_REG_Q20) == 0xdeadbeef
assert mu.reg_read(UC_ARM64_REG_X19) == 0xabcdef and mu.reg_read(UC_ARM64_REG_X20) == 0x777
print('registers preserved')

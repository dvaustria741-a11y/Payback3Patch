#!/usr/bin/env python3
"""Emulates the compiled HUD blob (assets/hud_images.bin, 3.0.5 addresses) with unicorn: no APK needed. Fake player entry, ped and vehicle objects.
Checks: on foot = ped bar only (health of the ped); driving = ped bar still shows the PED's health (not the vehicle's) and a vehicle bar (own fill + frame) appears below it;
vehicle fill follows the vehicle's health; a game loaded while driving finds the rider; back on foot the vehicle bar disappears.
usage: python3 tools/hud/test_vehicle_bar.py   (repo root)"""
import json, os, struct, sys
from unicorn import *
from unicorn.arm64_const import *
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
meta = json.load(open(R + '/assets/hud_images.json')); code = open(R + '/assets/hud_images.bin', 'rb').read(); sym = meta['sym']
cfg = json.load(open(R + '/assets/hud/hud.json'))['images']
TABLE, REF, SCOPE_G, DRAW, PEDTAB, PEDS, SLOT, INVEH, HP, VS = 0x2f99e44, 0x1a2, 0x2a2, 0x24f004, 0x2fb2d40, 0x2faed38, 0x2faeb70, 0x537e3d8, 0x537ec58, 0x537ec78
L, TBL = 0x5380000, 0x5390000
uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM); uc.mem_map(0, 0x8000000, UC_PROT_ALL)
uc.mem_write(L, code)
W = lambda a, f, *v: uc.mem_write(a, struct.pack(f, *v))
for k, v in dict(cfg_vaddr=L + sym['cfg_vaddr'], cfg_prev_a=0x1000, cfg_prev_b=0x1000, cfg_table=TBL, cfg_count=0, cfg_rx=0, cfg_ry=0, cfg_rw=100, cfg_rh=100).items():
    W(L + sym[k], '<I', v)
W(0x1000, '<I', 0xd65f03c0)                                     # prev site = ret
# atlas layers as patch_hud_images.py would write them (x, y arbitrary)
SHOW = dict(health_fill=5, health_frame=6, vehicle_frame=8); sizes = {'health_fill.png': (258, 21), 'health_frame.png': (322, 51), 'vehicle_frame.png': (322, 51)}
lay = [e for e in cfg if e['show'] in SHOW]; assert [e['show'] for e in lay] == ['health_fill', 'health_frame', 'vehicle_frame'], lay
for i, e in enumerate(lay):
    w, h = sizes[e['png']]; W(TBL + i * 24, '<ffHHHHII', e['dx'], e['dy'], 10 + i * 400, 1700, w, h, 0xa58ae5 if e['show'] == 'health_fill' else 0xffffff, SHOW[e['show']])
W(L + sym['cfg_count'], '<I', len(lay))
W(TABLE + REF * 28, '<7f', 0, .1, .1, .2, .2, 100.0, 100.0)    # pause glyph (w = h = 100)
W(TABLE + SCOPE_G * 28, '<7f', 0, 1190 / 2048, 1692 / 2048, 1325 / 2048, 1827 / 2048, 135.0, 135.0)
TI_PED, TI_VEH = 0x3000000, 0x3000200
uc.mem_write(TI_PED + 0x41, b'\1'); uc.mem_write(TI_VEH + 0x41, b'\0')
OBJ = lambda i: 0x4000000 + i * 0x1000
def mkobj(i, kind, health):
    W(OBJ(i) + 0x18, '<Q', TI_PED if kind == 1 else TI_VEH); W(OBJ(i) + 0x600, '<h', health); W(PEDS + i * 8, '<Q', OBJ(i))
st = dict(calls=[], pipe=b'')
def intr(_u, n, _):
    nr = uc.reg_read(UC_ARM64_REG_X8); x0, x1, x2 = (uc.reg_read(r) for r in (UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2)); ret = 0
    if nr == 113: uc.mem_write(x1, struct.pack('<qq', 100, 0))
    elif nr == 59: uc.mem_write(x0, struct.pack('<ii', 30, 31))
    elif nr == 64:
        try: st['pipe'] = bytes(uc.mem_read(x1, x2)); ret = x2
        except UcError: ret = -14
    elif nr == 63: uc.mem_write(x1, st['pipe'][:x2]); ret = x2
    else: raise RuntimeError('syscall %d' % nr)
    uc.reg_write(UC_ARM64_REG_X0, ret & 0xffffffffffffffff)
uc.hook_add(UC_HOOK_INTR, intr)
def hook(_u, addr, size, _):
    g = struct.unpack('<7f', bytes(uc.mem_read(TABLE + REF * 28, 28)))
    s0 = struct.unpack('<f', struct.pack('<I', uc.reg_read(UC_ARM64_REG_Q0) & 0xffffffff))[0]; s1 = struct.unpack('<f', struct.pack('<I', uc.reg_read(UC_ARM64_REG_Q1) & 0xffffffff))[0]
    st['calls'].append(dict(col=uc.reg_read(UC_ARM64_REG_X1) & 0xffffffff, x=s0, y=s1, w=g[5], h=g[6]))
    uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_LR))
uc.hook_add(UC_HOOK_CODE, hook, None, DRAW, DRAW)
def frame(invehicle, c0):
    W(INVEH, '<B', 1 if invehicle else 0); W(SLOT, '<i', 0); W(PEDTAB + 0xc0, '<H', c0); W(PEDTAB + 0xc2, '<H', 0xffff)
    st['calls'] = []; uc.reg_write(UC_ARM64_REG_SP, 0x7ff8000); uc.reg_write(UC_ARM64_REG_LR, 0x7ff0000)
    uc.reg_write(UC_ARM64_REG_X0, REF); uc.reg_write(UC_ARM64_REG_X1, 0xE6FFFFFF)
    uc.reg_write(UC_ARM64_REG_Q0, struct.unpack('<I', struct.pack('<f', 300.0))[0]); uc.reg_write(UC_ARM64_REG_Q1, struct.unpack('<I', struct.pack('<f', 80.0))[0])
    uc.emu_start(L + sym['hook_a'], 0x7ff0000, count=200000)
    return list(st['calls'])
ok = True
def check(c, m):
    global ok
    if not c: ok = False; print('FAIL:', m)
FULL = 258.0   # fill sprite width at 100 %
def split(c):   # -> dict of what was drawn
    d = dict(vfill=None, pfill=None, pframe=False, vframe=False)
    for x in c:
        if (x['col'] & 0xffffff) == 0x4e3ae0: d['vfill'] = x
        elif (x['col'] & 0xffffff) == 0xa58ae5: d['pfill'] = x
        elif x['w'] == 322 and x['y'] < 80 + 100 * (cfg[1]['dy'] + 0.2): d['pframe'] = x
        elif x['w'] == 322: d['vframe'] = x
    return d
mkobj(5, 1, 80); mkobj(9, 0, 600)
d = split(frame(False, 5)); print('on foot', d)
check(d['pfill'] and abs(d['pfill']['w'] - FULL * 0.8) < 0.5 and d['pframe'] and not d['vfill'] and not d['vframe'], 'on foot: ped bar only, 80%')
d = split(frame(True, 9)); print('driving', d)
check(d['pfill'] and abs(d['pfill']['w'] - FULL * 0.8) < 0.5, 'driving: ped bar must show the PED health (80%%), got %s' % (d['pfill'],))
check(d['vfill'] and abs(d['vfill']['w'] - FULL) < 0.5 and d['vframe'], 'driving: vehicle bar full (first sight) with frame')
check(d['vframe'] and d['pframe'] and abs((d['vframe']['y'] - d['pframe']['y']) - 100 * (cfg[2]['dy'] - cfg[1]['dy'])) < 0.01 and d['vframe']['x'] == d['pframe']['x'], 'vehicle frame directly below the health frame, same x')
check(d['vfill'] and d['pfill'] and abs((d['vfill']['y'] - d['pfill']['y']) - d['vframe']['y'] + d['pframe']['y']) < 0.01, 'vehicle fill moved down by the same step')
mkobj(9, 0, 300); mkobj(5, 1, 40)
d = split(frame(True, 9)); check(d['vfill'] and abs(d['vfill']['w'] - FULL * 0.5) < 0.5 and abs(d['pfill']['w'] - FULL * 0.4) < 0.5, 'driving: vehicle 50%%, ped 40%%: %s' % d)
mkobj(9, 0, 0); d = split(frame(True, 9)); check(not d['vfill'] and d['vframe'], 'wrecked vehicle: frame only')
mkobj(9, 0, 300); d = split(frame(False, 5)); check(not d['vfill'] and not d['vframe'] and d['pfill'], 'back on foot: no vehicle bar')
# seated: the entry points back at the PED while the flag is still set; the vehicle comes from ped+0x648
mkobj(5, 1, 80); mkobj(9, 0, 600); W(OBJ(5) + 0x648, '<Q', OBJ(9)); frame(False, 5)
d = split(frame(True, 5)); check(d['vfill'] and abs(d['pfill']['w'] - FULL * 0.8) < 0.5 and d['vframe'], 'seated (entry = ped, ped+0x648 = vehicle): vehicle bar must show: %s' % d)
d = split(frame(False, 5)); check(not d['vfill'] and not d['vframe'], 'on foot with a stale vehicle link: no vehicle bar')
W(OBJ(5) + 0x648, '<Q', 0); d = split(frame(True, 5)); check(not d['vframe'] and d['pfill'], 'flag set but no link: ped bar only')
# game loaded while driving: no ped learned, rider found by the scan (ped.+0x648 = vehicle, +0xa6c = 0)
uc.mem_write(HP, bytes(32)); uc.mem_write(VS, bytes(24)); mkobj(77, 1, 90); W(OBJ(77) + 0x648, '<Q', OBJ(9)); W(OBJ(77) + 0xa6c, '<B', 0); mkobj(5, 0, 1)   # slot 5 is now junk: not a ped
mkobj(9, 0, 500); got = None
for i in range(8):
    d = split(frame(True, 9))
    if d['pfill']: got = i; break
print('rider found after', got, 'frames', d)
check(got is not None and got <= 4 and abs(d['pfill']['w'] - FULL * 0.9) < 0.5 and d['vfill'], 'rider scan failed')
d = split(frame(True, 9)); check(abs(d['pfill']['w'] - FULL * 0.9) < 0.5, 'rider stays learned')
W(PEDS + 9 * 8, '<Q', 0xdead0000); d = split(frame(True, 9)); check(not d['vfill'], 'unreadable vehicle object draws nothing (no crash)')
print('OK' if ok else 'FAILED'); sys.exit(0 if ok else 1)

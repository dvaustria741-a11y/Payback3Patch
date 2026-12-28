#!/usr/bin/env python3
"""Helmet core (tools/helmet/helmet.c, assets/helmet.bin): HELMET button in the vehicle HUD (tap = on/off), part of the health lost while it is on is given back,
off again when you leave the vehicle, plus a probe line "V a b c" (vehicle type bytes) to read the bike rule on a device.
usage: patch_helmet.py split_config.arm64_v8a.apk   (after patch_menu.py, patch_camera_btn.py and patch_radio_ui.py; before patch_licm.py; P3_HELMET=0 disables)
Sites (v3.0.5): 0x215230 vehicle HUD call, 0x329ea4 frame loop call, 0x127314 anim builder call (put-on animation). patch_radio_ui.py already redirects both to its own hooks, so the current `bl` target is read
and stored as cfg_next_*; the helmet hooks run it and then do their own work."""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__))); from p3ver import A, F  # v3.0.6: A() maps 3.0.5 addresses, F() picks the _306 blob
import hashlib, json, os, struct, sys, zipfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import patch_menu as M
from patch_menu import bl_, w, put

SITE_HUD, SITE_TICK = A(0x215230), A(0x329ea4)
SITE_ANIM, ANIM_ORIG = A(0x127314), A(0x364adc)     # anim builder: `bl 0x364adc` (moving-jump layer builder); P3_HELMET_ANIM=0 leaves it alone
HANIM = os.environ.get('P3_HELMET_ANIM', '1') != '0'
CAVE_LIMIT = 0x20000


def bl_target(d, a):
    i = w(d, a)
    assert (i >> 26) == 0x25, 'site 0x%x is not a bl' % a
    off = i & 0x3ffffff
    if off & 0x2000000: off -= 0x4000000
    return a + off * 4


def patch_so(data):
    d = bytearray(data)
    if not (len(d) > 0x400000 and (w(d, SITE_HUD) >> 26) == 0x25 and (w(d, SITE_TICK) >> 26) == 0x25):
        print('patch_helmet: unexpected lib, skipped'); return bytes(d)
    nt = struct.unpack_from('<IIQQQQQQ', d, M.PHDR_NOTE)
    if nt[0] == 4:
        print('patch_helmet: patch_menu cave not present, skipped'); return bytes(d)
    assert nt[0] == 1 and nt[1] == 5 and nt[3] == 0x5380000, 'patch_menu cave missing (run patch_menu.py first)'
    off, size = nt[2], nt[5]
    assert nt[6] == size and off + size == len(d), 'menu cave is not the last thing in the lib file'
    nh, nk = bl_target(d, SITE_HUD), bl_target(d, SITE_TICK)
    if HANIM:
        assert bl_target(d, SITE_ANIM) == ANIM_ORIG, 'anim builder call site 0x%x does not call 0x%x (other game build?)' % (SITE_ANIM, ANIM_ORIG)
    assert nh >= 0x5380000 and nk >= 0x5380000, 'radio_ui hooks are not in place (run patch_radio_ui.py first); chain would skip them'
    meta = json.load(open(os.path.join(HERE, '..', 'assets', F('helmet.json'))))
    code = bytearray(open(os.path.join(HERE, '..', 'assets', F('helmet.bin')), 'rb').read())
    assert hashlib.sha1(code).hexdigest() == meta['sha1'], 'helmet.bin does not match helmet.json'
    at = 0x5380000 + size; sym = meta['sym']
    assert at % 16 == 0 and size + len(code) <= CAVE_LIMIT, 'code cave full'
    struct.pack_into('<I', code, sym['cfg_vaddr'], at + sym['cfg_vaddr'])
    struct.pack_into('<I', code, sym['cfg_next_hud'], nh)
    struct.pack_into('<I', code, sym['cfg_next_tick'], nk)
    struct.pack_into('<I', code, sym['cfg_next_anim'], ANIM_ORIG)
    d += code
    struct.pack_into('<QQ', d, M.PHDR_NOTE + 32, size + len(code), size + len(code))
    put(d, SITE_HUD, bl_(SITE_HUD, at + sym['hook_hud']))
    put(d, SITE_TICK, bl_(SITE_TICK, at + sym['hook_tick']))
    if HANIM: put(d, SITE_ANIM, bl_(SITE_ANIM, at + sym['hook_anim']))      # needs slot 35 of the male anim file to hold assets/helmet_anim.bin (patch_anim.py, same switch)
    return bytes(d)


def patch_apk(apk):
    out = apk + '.new'
    with zipfile.ZipFile(apk) as zi, zipfile.ZipFile(out, 'w') as zo:
        for info in zi.infolist():
            data = zi.read(info.filename)
            if info.filename == M.LIB:
                new = patch_so(data)
                if new != data: print('patched', M.LIB, 'helmet (button, damage cut%s)' % (', put-on animation' if HANIM else ''))
                data = new
            zo.writestr(info, data, compress_type=info.compress_type)
    os.replace(out, apk)


if __name__ == '__main__':
    if os.environ.get('P3_HELMET', '1') == '0':
        print('helmet patch disabled'); sys.exit(0)
    patch_apk(sys.argv[1])

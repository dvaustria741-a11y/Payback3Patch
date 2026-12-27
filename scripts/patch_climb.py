#!/usr/bin/env python3
"""Parkour / climbing (tools/climb/climb.c -> assets/climb_code.bin; clip frames in slot 35 come from patch_anim.py + assets/climb.bin; docs/CLIMB.md).
Jump towards a low wall / ledge (0.55-2.0 m): under 1.2 m the character vaults over it, higher it reaches, hangs (climb idle), pulls up and stands on top.
usage: patch_climb.py split_config.arm64_v8a.apk   (after patch_menu.py, patch_jump.py and patch_helmet.py; before patch_licm.py; P3_CLIMB=0 disables)
Sites (v3.0.5): 0x2d8260 `bl 0x364ac8` in the player update (stores the desired-move vector) -> hook_tick; 0x127314 `bl 0x364adc` in the anim builder (moving-jump layer) -> hook_anim; 0x2d6c40 `bl 0x365044` (player jump, w1 = Jump button byte) -> hook_jump."""
import hashlib, json, os, struct, sys, zipfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import patch_menu as M
from patch_menu import bl_, w, put

SITE_TICK, SITE_ANIM, SITE_JUMP = 0x2d8260, 0x127314, 0x2d6c40
OLD_TICK, OLD_ANIM, OLD_JUMP = 0x364ac8, 0x364adc, 0x365044
CAVE_LIMIT = 0x20000


def bl_target(d, a):
    i = w(d, a)
    assert (i >> 26) == 0x25, 'site 0x%x is not a bl' % a
    off = i & 0x3ffffff
    if off & 0x2000000: off -= 0x4000000
    return a + off * 4


def patch_so(data):
    d = bytearray(data)
    if not (len(d) > 0x400000 and (w(d, SITE_TICK) >> 26) == 0x25 and (w(d, SITE_ANIM) >> 26) == 0x25 and (w(d, SITE_JUMP) >> 26) == 0x25):
        print('patch_climb: unexpected lib, skipped'); return bytes(d)
    if bl_target(d, SITE_TICK) != OLD_TICK or bl_target(d, SITE_ANIM) != OLD_ANIM or bl_target(d, SITE_JUMP) != OLD_JUMP:
        print('patch_climb: sites are not the stock calls (other lib version or already patched), skipped'); return bytes(d)
    nt = struct.unpack_from('<IIQQQQQQ', d, M.PHDR_NOTE)
    if nt[0] == 4:
        print('patch_climb: patch_menu cave not present, skipped'); return bytes(d)
    assert nt[0] == 1 and nt[1] == 5 and nt[3] == 0x5380000, 'patch_menu cave missing (run patch_menu.py first)'
    off, size = nt[2], nt[5]
    assert nt[6] == size and off + size == len(d), 'menu cave is not the last thing in the lib file'
    meta = json.load(open(os.path.join(HERE, '..', 'assets', 'climb_code.json')))
    code = bytearray(open(os.path.join(HERE, '..', 'assets', 'climb_code.bin'), 'rb').read())
    assert hashlib.sha1(code).hexdigest() == meta['sha1'], 'climb_code.bin does not match climb_code.json'
    at = 0x5380000 + size; sym = meta['sym']
    assert at % 16 == 0 and size + len(code) <= CAVE_LIMIT, 'code cave full'
    assert 0x537ed00 + 0x100 <= 0x537ee58, 'climb state does not fit the free BSS block'
    struct.pack_into('<I', code, sym['cfg_vaddr'], at + sym['cfg_vaddr'])
    d += code
    struct.pack_into('<QQ', d, M.PHDR_NOTE + 32, size + len(code), size + len(code))
    put(d, SITE_TICK, bl_(SITE_TICK, at + sym['hook_tick']))
    put(d, SITE_ANIM, bl_(SITE_ANIM, at + sym['hook_anim']))
    put(d, SITE_JUMP, bl_(SITE_JUMP, at + sym['hook_jump']))
    return bytes(d)


def patch_apk(apk):
    out = apk + '.new'
    with zipfile.ZipFile(apk) as zi, zipfile.ZipFile(out, 'w') as zo:
        for info in zi.infolist():
            data = zi.read(info.filename)
            if info.filename == M.LIB:
                new = patch_so(data)
                if new != data: print('patched', M.LIB, 'climb (tick + anim hooks)')
                data = new
            zo.writestr(info, data, compress_type=info.compress_type)
    os.replace(out, apk)


if __name__ == '__main__':
    if os.environ.get('P3_CLIMB', '1') == '0':
        print('climb patch disabled'); sys.exit(0)
    patch_apk(sys.argv[1])

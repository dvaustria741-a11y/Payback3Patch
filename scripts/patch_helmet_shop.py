#!/usr/bin/env python3
"""Helmet shop, step 1: one extra shop spot (counter, weapon slot, keeper, keeper facing) copied from shop 0 and moved a few metres (tools/helmet_shop/helmet_shop.c, assets/helmet_shop.bin).
usage: patch_helmet_shop.py split_config.arm64_v8a.apk   (after patch_menu.py: appends to its cave, before patch_licm.py; P3_HELMET_SHOP=0 disables)

Site (v3.0.5): 0x3d26bc `bl 0x3fddbc` (SHOP_Init, called by the level loader right after the loc lists are filled) -> bl hook_shop_init.
The hook adds one entry to loc lists 10 (Shop), 11 (ShopWeapon), 12 (Shopkeeper), 13 (ShopkeeperFacing) and then runs the real SHOP_Init.
This step only clones the gun shop; it does not sell helmets yet."""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__))); from p3ver import A, F  # v3.0.6: A() maps 3.0.5 addresses, F() picks the _306 blob
import hashlib, json, os, struct, sys, zipfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import patch_menu as M
from patch_menu import bl_, w, put

SITE = A(0x3d26bc)
SHOP_INIT = A(0x3fddbc)
GUARDS = {SITE: bl_(SITE, SHOP_INIT), SHOP_INIT: 0xa9be7bfd, A(0x475748): 0xa9bd7bfd}
CAVE_LIMIT = 0x20000


def patch_so(data):
    d = bytearray(data)
    g = GUARDS
    if not all(w(d, a) == v for a, v in g.items()):
        print('patch_helmet_shop: lib is not v3.0.5, skipped'); return bytes(d)
    nt = struct.unpack_from('<IIQQQQQQ', d, M.PHDR_NOTE)
    assert nt[0] == 1 and nt[1] == 5 and nt[3] == 0x5380000, 'patch_menu cave missing (run patch_menu.py first)'
    off, size = nt[2], nt[5]
    assert nt[6] == size and off + size == len(d), 'menu cave is not the last thing in the lib file'
    meta = json.load(open(os.path.join(HERE, '..', 'assets', F('helmet_shop.json'))))
    code = bytearray(open(os.path.join(HERE, '..', 'assets', F('helmet_shop.bin')), 'rb').read())
    assert hashlib.sha1(code).hexdigest() == meta['sha1'], 'helmet_shop.bin does not match helmet_shop.json'
    at = 0x5380000 + size; sym = meta['sym']
    assert at % 16 == 0 and size + len(code) <= CAVE_LIMIT, 'code cave full'
    struct.pack_into('<I', code, sym['cfg_vaddr'], at + sym['cfg_vaddr'])
    d += code
    struct.pack_into('<QQ', d, M.PHDR_NOTE + 32, size + len(code), size + len(code))
    put(d, SITE, bl_(SITE, at + sym['hook_shop_init']))
    return bytes(d)


def patch_apk(apk):
    out = apk + '.new'
    with zipfile.ZipFile(apk) as zi, zipfile.ZipFile(out, 'w') as zo:
        for info in zi.infolist():
            data = zi.read(info.filename)
            if info.filename == M.LIB:
                new = patch_so(data)
                if new != data: print('patched', M.LIB, 'helmet shop (extra shop spot)')
                data = new
            zo.writestr(info, data, compress_type=info.compress_type)
    os.replace(out, apk)


if __name__ == '__main__':
    if os.environ.get('P3_HELMET_SHOP', '1') == '0':
        print('helmet shop patch disabled'); sys.exit(0)
    patch_apk(sys.argv[1])

#!/usr/bin/env python3
"""Minimap in the GTA 6 style: rounded rectangle instead of the circle (tools/minimap/minimap.c, assets/minimap.bin).
usage: patch_minimap.py split_config.arm64_v8a.apk   (after patch_menu.py: appends to its cave; P3_MINIMAP=0 disables)

The stock minimap is a 64 segment triangle fan drawn by the big HUD function (0x1fe300..0x205800). Sites (v3.0.5):
  0x1fed40 / 0x1fed60  `bl sincosf` (rim point of the fan, once for the next and once for this angle) -> bl hook_fan (rounded rectangle point)
  0x2025b0             `bl sincosf` that places the "N" badge (glyph 0x169) on the rim                   -> bl hook_n (fixed at the top-right corner)
  0x1feffc / 0x1ff02c  `str s1,[sp,#0x80]` (radius the map icons are clamped to)                         -> bl hook_rad (a bit smaller, icons stay inside)
  0x455a30 / 0x4559e0 / 0x454fd0  perspective tilt of the road points (hook_pt_a / hook_pt_b / entry_hook), OFF by default, P3_MINIMAP_TILT=1 enables
P3_MINIMAP_PROBE=1 (off by default): the fan is drawn in magenta instead of grey."""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__))); from p3ver import A, F, G  # v3.0.6: A() maps 3.0.5 addresses, F() picks the _306 blob
import hashlib, json, os, struct, sys, zipfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import patch_menu as M
from patch_menu import b_, bl_, w, put

SINCOS = A(0x5b5c00)
FAN_SITES = (A(0x1fed40), A(0x1fed60))
N_SITE = A(0x2025b0)
RAD_SITES = (A(0x1feffc), A(0x1ff02c))
TILT_A, TILT_B, ENTRY = A(0x455a30), A(0x4559e0), A(0x454fd0)   # tilt: `str d2,[sp,#0x58]` / `tst w0,#0xff` in the point loop of 0x455878, entry `sub sp,sp,#0x130` of 0x454fd0
GUARDS = {A(0x1fed40): 0x940edbb0, A(0x1fed60): 0x940edba8, A(0x2025b0): 0x940ecd94, A(0x1feffc): 0xbd0083e1, A(0x1ff02c): 0xbd0083e1,
          A(0x1fed8c): 0x528fefe1, A(0x1fed90): 0x528fefe2, A(0x1fed94): 0x528fefe3, A(0x1fed9c): 0x72bfefe1, A(0x1feda0): 0x72bfefe2, A(0x1feda4): 0x72bfefe3,
          A(0x2003bc): 0x0b0d0195, A(0x2003dc): 0x32081d95, A(0x24f004): 0xFC190FEE, A(0x24f6b4): 0x2F00E400,
          A(0x455a30): 0xfd002fe2, A(0x4559e0): 0x72001c1f, A(0x454fd0): 0xd104c3ff, A(0x454fd4): 0x6d0a3bef}
GUARDS = G('minimap', GUARDS)
PROBE = {A(0x1fed8c): 0x52801fe1, A(0x1fed90): 0x52801fe2, A(0x1fed94): 0x52801fe3,        # mov wN,#0x00ff
         A(0x1fed9c): 0x72bfffe1, A(0x1feda0): 0x72bfffe2, A(0x1feda4): 0x72bfffe3,
         A(0x2003bc): 0x32089ff5, A(0x2003dc): 0x32089ff5}      # polylines (turf lines, police circle): mov w21,#0xff00ff00 = bright green        # movk wN,#0xffff,lsl #16  -> 0xffff00ff (magenta)
CAVE_LIMIT = 0x9000


def patch_so(data):
    d = bytearray(data)
    if not all(w(d, a) == v for a, v in GUARDS.items()):
        print('patch_minimap: lib is not v3.0.5, skipped'); return bytes(d)
    nt = struct.unpack_from('<IIQQQQQQ', d, M.PHDR_NOTE)
    assert nt[0] == 1 and nt[1] == 5 and nt[3] == 0x5380000, 'patch_menu cave missing (run patch_menu.py first)'
    off, size = nt[2], nt[5]
    assert nt[6] == size and off + size == len(d), 'menu cave is not the last thing in the lib file'
    meta = json.load(open(os.path.join(HERE, '..', 'assets', F('minimap.json'))))
    code = bytearray(open(os.path.join(HERE, '..', 'assets', F('minimap.bin')), 'rb').read())
    assert hashlib.sha1(code).hexdigest() == meta['sha1'], 'minimap.bin does not match minimap.json'
    at = 0x5380000 + size; sym = meta['sym']
    assert at % 16 == 0 and size + len(code) <= CAVE_LIMIT, 'code cave full'
    struct.pack_into('<I', code, sym['cfg_vaddr'], at + sym['cfg_vaddr'])
    d += code
    struct.pack_into('<QQ', d, M.PHDR_NOTE + 32, size + len(code), size + len(code))
    for s in FAN_SITES: put(d, s, bl_(s, at + sym['hook_fan']))
    put(d, N_SITE, bl_(N_SITE, at + sym['hook_n']))
    for s in RAD_SITES: put(d, s, bl_(s, at + sym['hook_rad']))
    if os.environ.get('P3_MINIMAP_TILT', '0') == '1':   # perspective tilt of the roads (tools/minimap/minimap.c); OFF by default (suspected crash source), P3_MINIMAP_TILT=1 turns it on
        put(d, TILT_A, bl_(TILT_A, at + sym['hook_pt_a'])); put(d, TILT_B, bl_(TILT_B, at + sym['hook_pt_b'])); put(d, ENTRY, b_(ENTRY, at + sym['entry_hook']))
    if os.environ.get('P3_MINIMAP_PROBE', '0') == '1':  # diagnostic colours (fan magenta, lines green); off by default
        for a, v in PROBE.items(): put(d, a, v)
    return bytes(d)


def patch_apk(apk):
    out = apk + '.new'
    with zipfile.ZipFile(apk) as zi, zipfile.ZipFile(out, 'w') as zo:
        for info in zi.infolist():
            data = zi.read(info.filename)
            if info.filename == M.LIB:
                new = patch_so(data)
                if new != data: print('patched', M.LIB, 'minimap (rounded rectangle)')
                data = new
            zo.writestr(info, data, compress_type=info.compress_type)
    os.replace(out, apk)


if __name__ == '__main__':
    if os.environ.get('P3_MINIMAP', '1') == '0':
        print('minimap patch disabled'); sys.exit(0)
    patch_apk(sys.argv[1])

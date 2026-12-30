#!/usr/bin/env python3
"""HUD draw trace (diagnostic, only when P3_TRACE=1, i.e. the workflow input hud_trace): tools/trace/trace.c, assets/trace.bin.
usage: patch_trace.py split_config.arm64_v8a.apk   (after patch_menu.py: appends to its cave, before patch_licm.py)

Entry hooks on the first instruction of seven draw functions (text 0x22f308, glyph 0x24f004, scaled glyph 0x24b4a4, glyph 0x24f8b8, rotated glyph 0x24f704, quad 0x251a98, 0x24c7cc; all start with a pre-index stp / str / sub on sp, which is
position independent): the first word is replaced by `b trampK`; the trampoline logs the call (caller address, id / string, x, y), runs the displaced word and continues at function + 4.
tools/hud/hud.c trace_show() prints the table (one line per call site) on screen while on foot. Used to find the code that draws the stars / ammo / weapon icon / money."""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__))); from p3ver import A, F
import hashlib, json, os, struct, sys, zipfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import patch_menu as M
from patch_menu import w, put

FUNCS = [A(0x22f308), A(0x24f004), A(0x24b4a4), A(0x24f8b8), A(0x24f704), A(0x251a98), A(0x24c7cc)]      # kind 0..6
GUARDS = {A(0x22f308): 0x6db63bef, A(0x24f004): 0xfc190fee, A(0x24b4a4): 0x6dba3bef, A(0x24f8b8): 0xfc1b0fec, A(0x24f704): 0xd101c3ff, A(0x251a98): 0xd10203ff, A(0x24c7cc): 0xd104c3ff}
CAVE_LIMIT = 0x20000


def b_(frm, to):
    return 0x14000000 | (((to - frm) >> 2) & 0x3ffffff)


def patch_so(data):
    d = bytearray(data)
    if not all(w(d, a) == v for a, v in GUARDS.items()):
        print('patch_trace: lib is not v3.0.5 / v3.0.6, skipped'); return bytes(d)
    nt = struct.unpack_from('<IIQQQQQQ', d, M.PHDR_NOTE)
    assert nt[0] == 1 and nt[1] == 5 and nt[3] == 0x5380000, 'patch_menu cave missing (run patch_menu.py first)'
    off, size = nt[2], nt[5]
    assert nt[6] == size and off + size == len(d), 'menu cave is not the last thing in the lib file'
    meta = json.load(open(os.path.join(HERE, '..', 'assets', F('trace.json'))))
    code = bytearray(open(os.path.join(HERE, '..', 'assets', F('trace.bin')), 'rb').read())
    assert hashlib.sha1(code).hexdigest() == meta['sha1'], 'trace.bin does not match trace.json'
    at = 0x5380000 + size; sym = meta['sym']
    assert at % 16 == 0 and size + len(code) <= CAVE_LIMIT, 'code cave full'
    struct.pack_into('<I', code, sym['cfg_vaddr'], at + sym['cfg_vaddr'])
    struct.pack_into('<I', code, sym['cfg_mode'], 1 if os.environ.get('P3_TRACE_MODE', 'pause') == 'vehicle' else 0)   # 1 = vehicle HUD mode: every draw while in a vehicle
    for k, fn in enumerate(FUNCS):
        assert not (w(d, fn) >> 24) & 0x1f == 0x10 and (w(d, fn) >> 26) not in (5, 0x25), 'first instruction is PC-relative'
        struct.pack_into('<I', code, sym['disp%d' % k], w(d, fn))                         # displaced first instruction
        struct.pack_into('<I', code, sym['ret%d' % k], b_(at + sym['ret%d' % k], fn + 4))   # back into the function
    d += code
    struct.pack_into('<QQ', d, M.PHDR_NOTE + 32, size + len(code), size + len(code))
    for k, fn in enumerate(FUNCS): put(d, fn, b_(fn, at + sym['tramp%d' % k]))
    return bytes(d)


def patch_apk(apk):
    out = apk + '.new'
    with zipfile.ZipFile(apk) as zi, zipfile.ZipFile(out, 'w') as zo:
        for info in zi.infolist():
            data = zi.read(info.filename)
            if info.filename == M.LIB:
                new = patch_so(data)
                if new != data: print('patched', M.LIB, 'HUD draw trace (diagnostic)')
                data = new
            zo.writestr(info, data, compress_type=info.compress_type)
    os.replace(out, apk)


if __name__ == '__main__':
    if os.environ.get('P3_TRACE', '0') != '1':
        print('HUD trace off (P3_TRACE=1 to enable)'); sys.exit(0)
    patch_apk(sys.argv[1])

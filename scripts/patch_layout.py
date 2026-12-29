#!/usr/bin/env python3
"""On-foot HUD layout (tools/layout/layout.c, assets/layout.bin): the stars move to the top-right and the weapon / ammo / money cluster moves down a little.
usage: patch_layout.py split_config.arm64_v8a.apk   (after patch_menu.py: appends to its cave, before patch_licm.py; P3_LAYOUT=0 disables; not combinable with the HUD draw trace, which hooks the same functions)

Entry hooks on the first instruction of the text (0x22f308) and glyph (0x24f004) draw functions (pre-index stp / str on sp, position independent): the first word becomes `b trampK`; the trampoline calls
layout_fix(kind, return address, saved d0..d3) which adds an offset to x / y for the listed call sites (found with the HUD draw trace), runs the displaced word and continues at function + 4."""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__))); from p3ver import A, F
import hashlib, json, os, struct, sys, zipfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import patch_menu as M
from patch_menu import w, put

FUNCS = [A(0x22f308), A(0x24f004), A(0x24b4a4)]      # kind 0 text, 1 glyph, 2 scaled glyph
GUARDS = {A(0x22f308): 0x6db63bef, A(0x24f004): 0xfc190fee, A(0x24b4a4): 0x6dba3bef}
GLYPHSC = A(0x24b4a4)
SKIP_TBNZ, SKIP_BNE, SLOT_CONT, LOOP_HEAD = A(0x20e304), A(0x20e334), A(0x20e330), A(0x20e2c0)   # stock weapon slot loop: hit test, `cmp w24, w19; b.ne` (not the held weapon), draw, loop head
CAVE_LIMIT = 0x20000


def b_(frm, to):
    return 0x14000000 | (((to - frm) >> 2) & 0x3ffffff)


def patch_so(data):
    d = bytearray(data)
    if not all(w(d, a) == v for a, v in GUARDS.items()):
        print('patch_layout: lib is not v3.0.5 / v3.0.6 (or the draw functions are already hooked), skipped'); return bytes(d)
    nt = struct.unpack_from('<IIQQQQQQ', d, M.PHDR_NOTE)
    assert nt[0] == 1 and nt[1] == 5 and nt[3] == 0x5380000, 'patch_menu cave missing (run patch_menu.py first)'
    off, size = nt[2], nt[5]
    assert nt[6] == size and off + size == len(d), 'menu cave is not the last thing in the lib file'
    meta = json.load(open(os.path.join(HERE, '..', 'assets', F('layout.json'))))
    code = bytearray(open(os.path.join(HERE, '..', 'assets', F('layout.bin')), 'rb').read())
    assert hashlib.sha1(code).hexdigest() == meta['sha1'], 'layout.bin does not match layout.json'
    at = 0x5380000 + size; sym = meta['sym']
    assert at % 16 == 0 and size + len(code) <= CAVE_LIMIT, 'code cave full'
    struct.pack_into('<I', code, sym['cfg_vaddr'], at + sym['cfg_vaddr'])
    for k, fn in enumerate(FUNCS):
        assert not (w(d, fn) >> 24) & 0x1f == 0x10 and (w(d, fn) >> 26) not in (5, 0x25), 'first instruction is PC-relative'
        struct.pack_into('<I', code, sym['disp%d' % k], w(d, fn))                         # displaced first instruction
        struct.pack_into('<I', code, sym['ret%d' % k], b_(at + sym['ret%d' % k], fn + 4))   # back into the function
    # redirect (the glyph call continues as a scaled glyph call): sctail runs the displaced first instruction of the scaled glyph draw and continues at its second instruction (not through the hook again)
    struct.pack_into('<I', code, sym['sctail'], w(d, GLYPHSC)); struct.pack_into('<I', code, sym['sctail'] + 4, b_(at + sym['sctail'] + 4, GLYPHSC + 4))
    for k in range(len(FUNCS)): struct.pack_into('<I', code, sym['sc%d' % k], b_(at + sym['sc%d' % k], at + sym['sctail']))
    d += code
    struct.pack_into('<QQ', d, M.PHDR_NOTE + 32, size + len(code), size + len(code))
    for k, fn in enumerate(FUNCS): put(d, fn, b_(fn, at + sym['tramp%d' % k]))
    # only the held weapon slot is drawn and tapped: the tap test is skipped (tbnz w8, #0 -> b), a slot that is not the held weapon goes straight to the loop head (b.ne -> loop head)
    assert (w(d, SKIP_TBNZ) & 0xfff8001f) == 0x37000008 and (w(d, SKIP_BNE) & 0xff00001f) == 0x54000001, 'weapon slot loop code differs'
    put(d, SKIP_TBNZ, b_(SKIP_TBNZ, SLOT_CONT))
    put(d, SKIP_BNE, 0x54000001 | ((((LOOP_HEAD - SKIP_BNE) >> 2) & 0x7ffff) << 5))
    return bytes(d)


def patch_apk(apk):
    out = apk + '.new'
    with zipfile.ZipFile(apk) as zi, zipfile.ZipFile(out, 'w') as zo:
        for info in zi.infolist():
            data = zi.read(info.filename)
            if info.filename == M.LIB:
                new = patch_so(data)
                if new != data: print('patched', M.LIB, 'HUD layout (stars top-right, cluster down)')
                data = new
            zo.writestr(info, data, compress_type=info.compress_type)
    os.replace(out, apk)


if __name__ == '__main__':
    if os.environ.get('P3_LAYOUT', '1') == '0':
        print('HUD layout patch disabled'); sys.exit(0)
    patch_apk(sys.argv[1])

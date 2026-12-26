#!/usr/bin/env python3
"""Synthetic test of scripts/patch_radio_ui.py: fake base.apk (empty UI atlas + FE.dat) and a fake lib that only has the words the patcher checks.
Checks the sprite packing (no overlap, inside the free area), the table, the cfg words and the three hook sites. Does NOT run any game code."""
import os, struct, sys, tempfile, zipfile, subprocess
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..', '..', 'scripts'), os.path.join(HERE, '..', 'atlas'), HERE]
import patch_radio_ui as P, patch_menu as M, amct, rgba4444 as R4, make_sprites as MS, patch_glyphs as G


def main():
    t = tempfile.mkdtemp()
    hd = dict(fmt=3, b13=0, b14=0, b15=0, w=2048, h=2048)
    atlas = amct.encode(hd, bytes(2048 * 2048 * 2))
    dat = b''.join(struct.pack('<HH', 0, 0) if i != 0x1a2 else struct.pack('<HHbHH', 100, 90, 0, 10, 20) for i in range(G.N_GLYPHS))
    base = os.path.join(t, 'base.apk')
    with zipfile.ZipFile(base, 'w') as z:
        z.writestr(G.ATLAS, atlas); z.writestr(G.DAT, dat)
    d = bytearray(0x400000 + 0x3000)
    struct.pack_into('<IIQQQQQQ', d, M.PHDR_NOTE, 1, 5, 0x400000, P.CAVE, P.CAVE, 0x3000, 0x3000, 0x4000)
    struct.pack_into('<IIQQQQQQ', d, P.PHDR_LOAD3, 1, 6, 0, 0x5000000, 0x5000000, 0, P.BSS_OLD_END + M.MEMSZ_ADD - 0x5000000, 0x4000)
    for a, v in P.GUARDS.items(): struct.pack_into('<I', d, a, v)
    for s, f in P.SITES: struct.pack_into('<I', d, s, M.bl_(s, f))
    split = os.path.join(t, 'split.apk')
    with zipfile.ZipFile(split, 'w') as z: z.writestr(M.LIB, bytes(d))
    P.main(base, split)
    lib = zipfile.ZipFile(split).read(M.LIB)
    meta = P.load_blob()[1]
    at = P.CAVE + 0x3000
    assert len(lib) == len(d) + meta['size'] + 8 * len(MS.ORDER), 'lib size'
    for (s, f), off in zip(P.SITES, (0, meta['tap_off'], meta['tick_off'])):
        assert M.w(lib, s) == M.bl_(s, at + off), 'site 0x%x' % s
    blob = lib[0x400000 + 0x3000:]
    g = lambda k: struct.unpack_from('<I', blob, meta[k])[0]
    assert g('cfg_vaddr') == at and g('cfg_table') == at + meta['size'] and (g('cfg_rx'), g('cfg_ry'), g('cfg_rw'), g('cfg_rh')) == (10, 20, 100, 90)
    tab = [struct.unpack_from('<HHHH', blob, meta['size'] + 8 * i) for i in range(len(MS.ORDER))]
    new = amct.decode(zipfile.ZipFile(base).read(G.ATLAS))[1]
    w = R4.atlas_view(new)
    fx, fy, fw, fh = MS.FREE
    owner = np.zeros((2048, 2048), np.int32)
    sp, _ = MS.build()
    for i, (n, (x, y, ww, hh)) in enumerate(zip(MS.ORDER, tab)):
        assert (ww, hh) == sp[n].shape[1::-1], n
        assert x >= fx + MS.PAD and y >= fy + MS.PAD and x + ww <= fx + fw - MS.PAD and y + hh <= fy + fh - MS.PAD, n
        assert not owner[y - 1:y + hh + 1, x - 1:x + ww + 1].any(), 'overlap/padding ' + n
        owner[y:y + hh, x:x + ww] = 1
        assert (w[y:y + hh, x:x + ww] == R4.pack(sp[n])).all(), n
    assert not w[:fy].any() and not w[fy:, fx + fw:].any(), 'wrote outside the free area'
    print('ok: %d sprites, blob %d + table %d bytes, atlas rects inside %s' % (len(tab), meta['size'], 8 * len(tab), MS.FREE))


if __name__ == '__main__':
    main()

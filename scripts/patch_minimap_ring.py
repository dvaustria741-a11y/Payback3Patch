#!/usr/bin/env python3
"""Minimap frame in the GTA 6 style: redraws the ring glyph 1 of the UI atlas FE.amct as a ROUNDED RECTANGLE ring.
usage: patch_minimap_ring.py base.apk   (P3_MINIMAP=0 disables; runs next to patch_glyphs.py, before patch_hud_images.py)

The stock minimap frame is glyph 1 (400 x 400 px at atlas 362,1; white ring 4 px wide centred 175.5 px from the glyph centre, soft black shadow
on both sides). The HUD function draws glyph 1 only in the minimap code (0x20100c stretched into the minimap box through 0x24b4a4, 0x2010b8
through 0x24f004); every other use of glyph 1 only asks for its size (0x24f6b4 / 0x24f6d8), which does not change. The fan that
patch_minimap.py reshapes uses the same centre and R = 175.5 glyph px, so the new ring is the rounded rectangle of minimap.c:
half width KX*R, half height KY*R, corner radius KR*R (KX / KY / KR must stay equal to tools/minimap/minimap.c).
The shadow keeps the radial profile measured on the stock ring, applied to the distance from the rectangle's edge.
Pixel format: RGBA4444 (tools/atlas/rgba4444.py)."""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__))); from p3ver import A, F  # v3.0.6: A() maps 3.0.5 addresses, F() picks the _306 blob
import os, shutil, struct, subprocess, sys, tempfile, zipfile
try:
    import numpy, PIL
except ImportError:
    import importlib
    _l = os.path.join(tempfile.gettempdir(), 'p3_pylibs')
    subprocess.check_call([sys.executable, '-m', 'pip', 'install', '-q', '--target', _l, 'numpy', 'pillow'])
    sys.path.insert(0, _l); importlib.invalidate_caches()
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'tools', 'atlas')]
import amct, rgba4444 as R4, patch_glyphs as G

GLYPH = (400, 400, 362, 1)            # w, h, x, y of glyph 1 (asserted against FE.dat)
R = 175.5                             # ring radius of the stock glyph = fan radius, in glyph px
KX, KY, KR = 0.92, 0.80, 0.28         # minimap.c
HALF_STROKE = 2.2
SHADOW = [(-26, 0), (-20, 6), (-12, 38), (-6, 100), (0, 125), (4, 110), (12, 94), (20, 59), (28, 29), (36, 11), (44, 3), (52, 0)]   # (px inside the edge, alpha 0..255), measured on the stock ring


def art():
    w, h, _x, _y = GLYPH
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    px, py = np.abs(xx - (w - 1) / 2), np.abs(yy - (h - 1) / 2)
    a, b, r = KX * R, KY * R, KR * R
    qx, qy = px - (a - r), py - (b - r)
    sd = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - r     # < 0 inside
    u = -sd
    cov = np.clip(0.5 + HALF_STROKE - np.abs(sd), 0, 1)
    su, sa = zip(*SHADOW)
    sh = np.interp(u, su, sa) / 255.0
    alpha = cov + sh * (1 - cov)
    white = np.where(alpha > 0, cov / np.maximum(alpha, 1e-6), 0)          # straight colour: white where the ring dominates, black in the shadow
    out = np.zeros((h, w, 4), np.uint8)
    out[..., :3] = np.rint(white * 255)[..., None]
    out[..., 3] = np.rint(alpha * 255)
    return out


def main(apk):
    if os.environ.get('P3_MINIMAP', '1') == '0':
        print('patch_minimap_ring: disabled'); return
    with zipfile.ZipFile(apk) as z:
        blob = z.read(G.ATLAS); dat = z.read(G.DAT)
    ent, _ = G.entries(dat)
    s, _e = ent[1]
    assert struct.unpack_from('<HHbHH', dat, s) == (GLYPH[0], GLYPH[1], 0, GLYPH[2], GLYPH[3]), 'glyph 1 is not the 400 x 400 ring of v3.0.5'
    hd, raw = amct.decode(blob)
    assert (hd['fmt'], hd['w'], hd['h']) == (3, 2048, 2048)
    words = R4.atlas_view(raw)
    w, h, x, y = GLYPH
    old = R4.unpack(words[y:y + h, x:x + w])
    assert old[200, 24, 3] >= 170 and old[200, 200, 3] == 0, 'the ring art is not where glyph 1 says (already patched?)'
    words[y:y + h, x:x + w] = R4.pack(art())
    raw2 = R4.to_bytes(words)
    new = amct.encode(hd, raw2); amct.verify(new, raw2)
    tmp = tempfile.mkdtemp(); p = os.path.join(tmp, G.ATLAS); os.makedirs(os.path.dirname(p)); open(p, 'wb').write(new)
    subprocess.run(['zip', '-q', '-X', '-0', os.path.abspath(apk), G.ATLAS], cwd=tmp, check=True); shutil.rmtree(tmp)
    with zipfile.ZipFile(apk) as z:
        assert z.read(G.ATLAS) == new
    print('patch_minimap_ring: glyph 1 is now a rounded rectangle ring')


if __name__ == '__main__':
    main(sys.argv[1])

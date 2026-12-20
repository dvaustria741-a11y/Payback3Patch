#!/usr/bin/env python3
"""Replaces the stock Shoot button glyph in the UI atlas Data/Additional/FE.amct (inside base.apk) with our own art.

The stock glyph is the crosshair circle at atlas pixels x 1461..1595, y 23..157 (135 x 135, found as the tight bounding box of the
non-empty pixels there, and checked here before writing). The new art (assets/glyphs/shoot_135.png) has exactly that size, so FE.dat
(glyph rects / sizes) is not touched. Pixels are stored as 8-bit luminance + 8-bit alpha like the rest of the atlas.
Atlas format: tools/atlas/amct.py. P3_GLYPHS=0 disables. Not tested in game.
"""
import os, shutil, subprocess, sys, tempfile, zipfile
try:
    import numpy, PIL
except ImportError:
    import importlib
    _libs = os.path.join(tempfile.gettempdir(), 'p3_pylibs')
    subprocess.check_call([sys.executable, '-m', 'pip', 'install', '-q', '--target', _libs, 'numpy', 'pillow'])
    sys.path.insert(0, _libs)
    importlib.invalidate_caches()
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'tools', 'atlas'))
import amct

ENT = 'assets/Data/Additional/FE.amct'
ART = os.path.join(HERE, '..', 'assets', 'glyphs')
SHOOT = (1461, 23, 135, 135)     # x, y, w, h in atlas pixels


def tight(img, x, y, w, h, pad=12):
    sub = img[y - pad:y + h + pad, x - pad:x + w + pad, 1] > 8
    ys, xs = np.where(sub)
    return (x - pad + xs.min(), y - pad + ys.min(), x - pad + xs.max() + 1, y - pad + ys.max() + 1)


def _clean_alpha(al, min_area=100, grow=2):
    """Drops stray low-alpha specks: keeps only connected shapes (alpha >= 128) of at least min_area px, grown by `grow` px so the
    anti-aliased edges survive; everything else gets alpha 0."""
    h, w = al.shape
    core = al >= 128
    seen = np.zeros((h, w), bool)
    keep = np.zeros((h, w), bool)
    for y0 in range(h):
        for x0 in range(w):
            if core[y0, x0] and not seen[y0, x0]:
                stack, comp = [(y0, x0)], []
                seen[y0, x0] = True
                while stack:
                    y, x = stack.pop(); comp.append((y, x))
                    for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
                        ny, nx = y + dy, x + dx
                        if 0 <= ny < h and 0 <= nx < w and core[ny, nx] and not seen[ny, nx]:
                            seen[ny, nx] = True; stack.append((ny, nx))
                if len(comp) >= min_area:
                    for y, x in comp: keep[y, x] = True
    for _ in range(grow):
        k = keep.copy()
        k[1:, :] |= keep[:-1, :]; k[:-1, :] |= keep[1:, :]; k[:, 1:] |= keep[:, :-1]; k[:, :-1] |= keep[:, 1:]
        keep = k
    return np.where(keep, al, 0)


def to_la(path):
    """Straight-alpha RGBA art -> the atlas pixel format. The stock atlas is PREMULTIPLIED (luminance follows alpha: about 24 where
    alpha is 1..32, about 243 where it is 200..255, measured on the stock Shoot glyph), so luminance is multiplied by alpha here."""
    a = np.array(Image.open(path).convert('RGBA')).astype(np.float32)
    lum = a[..., :3].mean(axis=2)
    al = _clean_alpha(a[..., 3])
    pre = lum * (al / 255.0)
    return np.stack([np.round(pre), al], axis=2).clip(0, 255).astype(np.uint8)


def main(apk):
    if os.environ.get('P3_GLYPHS', '1') == '0':
        print('patch_glyphs: disabled'); return
    with zipfile.ZipFile(apk) as z:
        blob = z.read(ENT)
    hd, raw = amct.decode(blob)
    assert (hd['fmt'], hd['w'], hd['h']) == (3, 2048, 2048), 'unexpected FE.amct layout'
    img = np.frombuffer(raw, np.uint8).reshape(2048, 2048, 2).copy()
    x, y, w, h = SHOOT
    bb = tight(img, x, y, w, h)
    assert bb == (x, y, x + w, y + h), 'stock Shoot glyph is not at the expected atlas rect: %r' % (bb,)
    new = to_la(os.path.join(ART, 'shoot_135.png'))
    assert new.shape == (h, w, 2)
    img[y:y + h, x:x + w] = new
    out = amct.encode(hd, img.tobytes())
    amct.verify(out, img.tobytes())
    tmp = tempfile.mkdtemp()
    p = os.path.join(tmp, ENT); os.makedirs(os.path.dirname(p)); open(p, 'wb').write(out)
    subprocess.run(['zip', '-q', '-X', '-0', os.path.abspath(apk), ENT], cwd=tmp, check=True)
    shutil.rmtree(tmp)
    with zipfile.ZipFile(apk) as z:
        assert z.read(ENT) == out and z.getinfo(ENT).compress_type == 0
    print('patch_glyphs: Shoot glyph replaced, FE.amct %d -> %d bytes' % (len(blob), len(out)))


if __name__ == '__main__':
    main(sys.argv[1])

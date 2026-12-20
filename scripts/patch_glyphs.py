#!/usr/bin/env python3
"""Adds a Scope glyph (id 0x2a2) to the UI glyph table Data/Additional/FE.dat inside base.apk. The atlas FE.amct is NOT changed:
the new glyph points at the stock Shoot crosshair circle (atlas pixels x 1461..1595, y 23..157, 135 x 135), so the Shoot button keeps
its stock icon and the Scope button reuses it.

FE.dat layout (read from the real loader at 0x247a74 in libpayback3.so v3.0.4): 0x313 entries; each is u16 w, u16 h, then
  w == 0xffff        -> alias of glyph h (4 bytes in total)
  w >= 1 and h >= 1  -> s8 offset, u16 x (atlas column), u16 y (atlas row) (9 bytes in total, top-left atlas pixel; checked by cropping
                        the stock HUD glyphs out of FE.amct with this order: the first version of this patch had x and y the wrong way round
                        and the Scope button showed a white wedge)
  otherwise          -> empty glyph (4 bytes in total)
Glyph 0x2a2 is an empty entry in the stock file and no code references that id (no mov/cmp/add/sub immediate in libpayback3.so, checked),
so it is turned into a 135 x 135 rect entry. The extra bytes after the 0x313 entries are kept as they are.
The stock Shoot rect is checked against the atlas pixels before FE.dat is written. P3_GLYPHS=0 disables. Not tested in game.
"""
import os, shutil, struct, subprocess, sys, tempfile, zipfile
try:
    import numpy, PIL
except ImportError:
    import importlib
    _libs = os.path.join(tempfile.gettempdir(), 'p3_pylibs')
    subprocess.check_call([sys.executable, '-m', 'pip', 'install', '-q', '--target', _libs, 'numpy', 'pillow'])
    sys.path.insert(0, _libs)
    importlib.invalidate_caches()
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'tools', 'atlas'))
import amct

ATLAS = 'assets/Data/Additional/FE.amct'
DAT = 'assets/Data/Additional/FE.dat'
SHOOT = (1461, 23, 135, 135)     # x, y, w, h in atlas pixels (stock Shoot crosshair circle)
SCOPE_ID = 0x2a2
N_GLYPHS = 0x313


def entries(d):
    """-> list of (start, end) byte ranges of the 0x313 entries, and the offset after the last one."""
    o, out = 0, []
    for _ in range(N_GLYPHS):
        s = o
        w, h = struct.unpack_from('<HH', d, o); o += 4
        if w != 0xffff and w >= 1 and h >= 1: o += 5
        out.append((s, o))
    return out, o


def tight(img, x, y, w, h, pad=12):
    sub = img[y - pad:y + h + pad, x - pad:x + w + pad, 1] > 8
    ys, xs = np.where(sub)
    return (x - pad + xs.min(), y - pad + ys.min(), x - pad + xs.max() + 1, y - pad + ys.max() + 1)


def build_dat(dat):
    ent, end = entries(dat)
    assert end <= len(dat), 'FE.dat is shorter than its entries'
    s, e = ent[SCOPE_ID]
    w, h = struct.unpack_from('<HH', dat, s)
    assert e - s == 4 and not (w != 0xffff and w >= 1 and h >= 1), 'glyph 0x%x is not an empty entry in this FE.dat' % SCOPE_ID
    x, y, sw, sh = SHOOT
    rec = struct.pack('<HHbHH', sw, sh, 0, x, y)
    return dat[:s] + rec + dat[e:]


def main(apk):
    if os.environ.get('P3_GLYPHS', '1') == '0':
        print('patch_glyphs: disabled'); return
    with zipfile.ZipFile(apk) as z:
        blob = z.read(ATLAS)
        dat = z.read(DAT)
        ctype = z.getinfo(DAT).compress_type
    hd, raw = amct.decode(blob)
    assert (hd['fmt'], hd['w'], hd['h']) == (3, 2048, 2048), 'unexpected FE.amct layout'
    img = np.frombuffer(raw, np.uint8).reshape(2048, 2048, 2)
    x, y, w, h = SHOOT
    assert tight(img, x, y, w, h) == (x, y, x + w, y + h), 'stock Shoot glyph is not at the expected atlas rect'
    new = build_dat(dat)
    ent, _ = entries(new)
    s, e = ent[SCOPE_ID]
    assert struct.unpack_from('<HHbHH', new, s) == (w, h, 0, x, y) and len(new) == len(dat) + 5
    tmp = tempfile.mkdtemp()
    p = os.path.join(tmp, DAT); os.makedirs(os.path.dirname(p)); open(p, 'wb').write(new)
    subprocess.run(['zip', '-q', '-X', '-0' if ctype == 0 else '-6', os.path.abspath(apk), DAT], cwd=tmp, check=True)
    shutil.rmtree(tmp)
    with zipfile.ZipFile(apk) as z:
        assert z.read(DAT) == new
    print('patch_glyphs: Scope glyph 0x%x added (stock Shoot crosshair rect), FE.dat %d -> %d bytes, atlas unchanged' % (SCOPE_ID, len(dat), len(new)))


if __name__ == '__main__':
    main(sys.argv[1])

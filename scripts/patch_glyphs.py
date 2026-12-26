#!/usr/bin/env python3
"""Scope button icon: puts assets/glyphs/scope_135.png (white + alpha, written as RGBA4444) in an empty area of the UI atlas FE.amct and adds
glyph 0x2a2 (empty in the stock FE.dat) pointing at it; assets/glyphs/helmet_100.png the same way as glyph 0x2a3 (helmet button). The stock Shoot icon is not touched. P3_GLYPHS=0 disables.
FE.dat layout (loader 0x247a74, v3.0.4): 0x313 entries of u16 w, u16 h; w == 0xffff is an alias; w,h >= 1 adds s8 offset, u16 x, u16 y."""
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
import amct, rgba4444 as R4

ATLAS = 'assets/Data/Additional/FE.amct'
DAT = 'assets/Data/Additional/FE.dat'
SCOPE = (1190, 1692, 135, 135)  # x, y, w, h: empty atlas area right of the custom HUD images
PNG = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'assets', 'glyphs', 'scope_135.png')
SCOPE_ID = 0x2a2
HELMET = (1190, 1840, 100, 100)   # helmet button icon: below the Scope icon, same size as the stock Camera glyph (0x1a4)
HELMET_PNG = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'assets', 'glyphs', 'helmet_100.png')
HELMET_ID = 0x2a3
GLYPHS = [(SCOPE_ID, SCOPE, PNG, 'scope_135.png'), (HELMET_ID, HELMET, HELMET_PNG, 'helmet_100.png')]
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


def build_dat(dat):
    for gid, (x, y, sw, sh), _, _ in GLYPHS:
        ent, end = entries(dat)
        assert end <= len(dat), 'FE.dat is shorter than its entries'
        s, e = ent[gid]
        w, h = struct.unpack_from('<HH', dat, s)
        assert e - s == 4 and not (w != 0xffff and w >= 1 and h >= 1), 'glyph 0x%x is not an empty entry in this FE.dat' % gid
        dat = dat[:s] + struct.pack('<HHbHH', sw, sh, 0, x, y) + dat[e:]
    return dat


def main(apk):
    if os.environ.get('P3_GLYPHS', '1') == '0':
        print('patch_glyphs: disabled'); return
    with zipfile.ZipFile(apk) as z:
        blob = z.read(ATLAS)
        dat = z.read(DAT)
        ctype = z.getinfo(DAT).compress_type
    hd, raw = amct.decode(blob)
    assert (hd['fmt'], hd['w'], hd['h']) == (3, 2048, 2048), 'unexpected FE.amct layout'
    words = R4.atlas_view(raw)                  # the atlas is RGBA4444 (see tools/atlas/rgba4444.py), not luminance + alpha
    from PIL import Image
    for gid, (x, y, w, h), png, name in GLYPHS:
        assert not words[y - 2:y + h + 2, x - 2:x + w + 2].any(), 'atlas area for glyph 0x%x is not empty' % gid
        icon = Image.open(png).convert('RGBA')
        assert icon.size == (w, h), '%s must be %d x %d' % (name, w, h)
        words[y:y + h, x:x + w] = R4.pack_mask(np.array(icon)[..., 3])     # white (R=G=B=15) + 4-bit alpha, tinted by the draw colour
    raw2 = R4.to_bytes(words)
    atlas = amct.encode(hd, raw2); amct.verify(atlas, raw2)
    new = build_dat(dat)
    ent, _ = entries(new)
    for gid, (x, y, w, h), _, _ in GLYPHS:
        s, e = ent[gid]
        assert struct.unpack_from('<HHbHH', new, s) == (w, h, 0, x, y)
    assert len(new) == len(dat) + 5 * len(GLYPHS)
    tmp = tempfile.mkdtemp()
    p = os.path.join(tmp, DAT); os.makedirs(os.path.dirname(p)); open(p, 'wb').write(new)
    subprocess.run(['zip', '-q', '-X', '-0' if ctype == 0 else '-6', os.path.abspath(apk), DAT], cwd=tmp, check=True)
    open(os.path.join(tmp, ATLAS), 'wb').write(atlas)
    subprocess.run(['zip', '-q', '-X', '-0', os.path.abspath(apk), ATLAS], cwd=tmp, check=True)
    shutil.rmtree(tmp)
    with zipfile.ZipFile(apk) as z:
        assert z.read(DAT) == new and z.read(ATLAS) == atlas
    print('patch_glyphs: Scope glyph 0x%x and Helmet glyph 0x%x added, FE.dat %d -> %d bytes' % (SCOPE_ID, HELMET_ID, len(dat), len(new)))


if __name__ == '__main__':
    main(sys.argv[1])

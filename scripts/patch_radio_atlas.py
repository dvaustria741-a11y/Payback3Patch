#!/usr/bin/env python3
"""Adds the radio panel sprites (assets/radio/*.png) to the game's UI atlas Data/Additional/FE.amct in base.apk.

Format and free area: see tools/atlas/amct.py and tools/atlas/radio_sprites.py. The sprites go into an atlas area
that no FE.dat glyph uses (checked: every non-empty pixel of the stock atlas lies inside a glyph rect). FE.dat is not
touched; the draw code reads the sprite rects from tools/atlas/radio_sprites.py's layout.
P3_RADIO_ATLAS=0 disables. Untested in game.
"""
import os, shutil, subprocess, sys, tempfile, zipfile
try:
    import numpy, PIL, scipy
except ImportError:
    import importlib
    _libs = os.path.join(tempfile.gettempdir(), 'p3_pylibs')
    subprocess.check_call([sys.executable, '-m', 'pip', 'install', '-q', '--target', _libs, 'numpy', 'pillow', 'scipy'])
    sys.path.insert(0, _libs)
    importlib.invalidate_caches()
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'tools', 'atlas'))
import amct, radio_sprites, rgba4444 as R4

ENT = 'assets/Data/Additional/FE.amct'


def main(apk):
    if os.environ.get('P3_RADIO_ATLAS', '1') == '0':
        print('patch_radio_atlas: disabled'); return
    with zipfile.ZipFile(apk) as z:
        blob = z.read(ENT)
    hd, raw = amct.decode(blob)
    assert (hd['fmt'], hd['w'], hd['h']) == (3, 2048, 2048), 'unexpected FE.amct layout %r' % ((hd['fmt'], hd['w'], hd['h']),)
    img = R4.atlas_view(raw)    # RGBA4444 words, see tools/atlas/rgba4444.py
    sprites, layout, pos = radio_sprites.build()
    fx, fy, fw, fh = radio_sprites.FREE
    assert not img[fy:fy + fh, fx:fx + fw].any(), 'atlas area for the radio sprites is not empty in this game build'
    for name, la in sprites.items():
        x, y = pos[name]
        img[y:y + la.shape[0], x:x + la.shape[1]] = R4.pack_mask(la[..., 1])    # sprites are [lum, alpha]: only the alpha is used, as a white mask
    new = amct.encode(hd, R4.to_bytes(img))
    amct.verify(new, R4.to_bytes(img))
    tmp = tempfile.mkdtemp()
    p = os.path.join(tmp, ENT); os.makedirs(os.path.dirname(p)); open(p, 'wb').write(new)
    subprocess.run(['zip', '-q', '-X', '-0', os.path.abspath(apk), ENT], cwd=tmp, check=True)
    shutil.rmtree(tmp)
    with zipfile.ZipFile(apk) as z:
        assert z.read(ENT) == new and z.getinfo(ENT).compress_type == 0
    print('patch_radio_atlas: %d sprites added, FE.amct %d -> %d bytes' % (len(sprites), len(blob), len(new)))


if __name__ == '__main__':
    main(sys.argv[1])

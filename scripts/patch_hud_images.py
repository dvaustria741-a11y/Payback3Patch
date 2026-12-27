#!/usr/bin/env python3
"""Adds the images listed in assets/hud/hud.json to the HUD. See docs/CUSTOM_HUD.md.
usage: patch_hud_images.py base.apk split_config.arm64_v8a.apk   (after patch_camera_btn.py; P3_HUD_IMAGES=0 disables)"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__))); from p3ver import A, F  # v3.0.6: A() maps 3.0.5 addresses, F() picks the _306 blob
import hashlib, json, os, shutil, struct, subprocess, sys, tempfile, zipfile
try:
    import numpy, PIL
except ImportError:
    import importlib
    _l = os.path.join(tempfile.gettempdir(), 'p3_pylibs')
    subprocess.check_call([sys.executable, '-m', 'pip', 'install', '-q', '--target', _l, 'numpy', 'pillow'])
    sys.path.insert(0, _l); importlib.invalidate_caches()
import numpy as np
from PIL import Image
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.join(HERE, '..')
sys.path[:0] = [HERE, os.path.join(ROOT, 'tools', 'atlas')]
import amct, rgba4444 as R4, patch_glyphs as G, patch_menu as M
FREE = (0, 1690, 1187, 358)                    # empty atlas area (asserted below)
SITES = ((A(0x201210), 'hook_a', 'cfg_prev_a'), (A(0x2011e4), 'hook_b', 'cfg_prev_b'))
SHOW = dict(foot=1, vehicle=2, both=3, scope=4, health_fill=5, health_frame=6)   # scope: drawn in the Scope button box (see tools/hud/hud.c)


def layers(path, height, rgb=None, dither=False):
    """Yields (uint16 RGBA4444 words, draw colour as abgr without alpha). See tools/atlas/rgba4444.py for the pixel format.
    Default: the PNG as it is (true colour, 4 bits per channel), drawn with white so the vertex colour changes nothing.
    rgb ('FFAA00'): the PNG's alpha only, drawn in that one flat colour (the colour comes from the vertex colour)."""
    im = Image.open(path).convert('RGBA')
    im = im.resize((max(1, round(im.width * height / im.height)), height), Image.LANCZOS)
    a = np.array(im)
    assert (a[..., 3] > 8).any(), path + ' is fully transparent'
    if rgb is not None:
        v = int(rgb, 16)
        yield R4.pack_mask(a[..., 3]), (v >> 16 & 255) | (v & 0xff00) | (v & 255) << 16
    else:
        yield R4.pack(a, dither), 0xFFFFFF


def rezip(apk, name, data):
    t = tempfile.mkdtemp(); p = os.path.join(t, name)
    os.makedirs(os.path.dirname(p)); open(p, 'wb').write(data)
    subprocess.run(['zip', '-q', '-X', '-0', os.path.abspath(apk), name], cwd=t, check=True); shutil.rmtree(t)


def bl_target(d, a):
    i = M.w(d, a); assert i >> 26 == 0x25, 'no bl at 0x%x' % a
    off = i & 0x3ffffff
    return a + (off - (1 << 26) if off >> 25 else off) * 4


def main(base, split):
    cfg = json.load(open(os.path.join(ROOT, 'assets', 'hud', 'hud.json')))
    if os.environ.get('P3_HUD_IMAGES', '1') == '0' or not cfg['images']:
        print('patch_hud_images: nothing to do'); return
    with zipfile.ZipFile(base) as z:
        blob = z.read(G.ATLAS); dat = z.read(G.DAT)
    hd, raw = amct.decode(blob)
    assert (hd['fmt'], hd['w'], hd['h']) == (3, 2048, 2048)
    words = R4.atlas_view(raw)
    fx, fy, fw, fh = FREE
    assert not words[fy:fy + fh, fx:fx + fw].any(), 'free atlas area is not empty'
    table, x, y, rowh = [], fx, fy, 0
    for e in cfg['images']:
        for lw, rgb in layers(os.path.join(ROOT, 'assets', 'hud', e['png']), int(e['height']), e.get('rgb'), bool(e.get('dither'))):
            h, w = lw.shape
            if x + w + 4 > fx + fw: x, y, rowh = fx, y + rowh, 0
            assert x + w + 4 <= fx + fw and y + h + 4 <= fy + fh, 'atlas area full: use smaller images'
            words[y + 2:y + 2 + h, x + 2:x + 2 + w] = lw
            table.append(struct.pack('<ffHHHHII', e['dx'], e['dy'], x + 2, y + 2, w, h, rgb, SHOW[e['show']]))
            x += w + 4; rowh = max(rowh, h + 4)
    raw2 = R4.to_bytes(words)
    new = amct.encode(hd, raw2); amct.verify(new, raw2)
    ent, _ = G.entries(dat); s, _e = ent[0x1a2]
    rw, rh, _o, rx, ry = struct.unpack_from('<HHbHH', dat, s)

    meta = json.load(open(os.path.join(ROOT, 'assets', F('hud_images.json'))))
    code = bytearray(open(os.path.join(ROOT, 'assets', F('hud_images.bin')), 'rb').read())
    assert hashlib.sha1(code).hexdigest() == meta['sha1']
    with zipfile.ZipFile(split) as z:
        d = bytearray(z.read(M.LIB))
    assert M.w(d, A(0x24f004)) == 0xFC190FEE and M.w(d, A(0x24f6b4)) == 0x2F00E400, 'lib is not v3.0.5'
    nt = struct.unpack_from('<IIQQQQQQ', d, M.PHDR_NOTE)
    off, size = nt[2], nt[5]
    assert nt[0] == 1 and nt[3] == 0x5380000 and off + size == len(d), 'patch_menu cave missing'
    at = 0x5380000 + size; sym = meta['sym']
    prev = [bl_target(d, site) for site, _h, _c in SITES]
    assert all(t >= 0x5380000 for t in prev), 'run patch_camera_btn.py first (it keeps the in-vehicle flag)'
    vals = dict(cfg_vaddr=at + sym['cfg_vaddr'], cfg_table=at + len(code), cfg_count=len(table), cfg_rx=rx, cfg_ry=ry, cfg_rw=rw, cfg_rh=rh)
    for (site, hook, c), t in zip(SITES, prev):
        vals[c] = t
    for k, v in vals.items():
        struct.pack_into('<I', code, sym[k], v)
    code += b''.join(table); code += b'\0' * (-len(code) % 16)
    assert size + len(code) <= 0x9000, 'code cave full'
    d += code
    struct.pack_into('<QQ', d, M.PHDR_NOTE + 32, size + len(code), size + len(code))
    for site, hook, _c in SITES:
        M.put(d, site, M.bl_(site, at + sym[hook]))
    rezip(base, G.ATLAS, new); rezip(split, M.LIB, bytes(d))
    # Originals travel inside base.apk untouched (unzip the .apks, then base.apk, to get them back): assets/p3patch/hud/
    hd_dir = os.path.join(ROOT, 'assets', 'hud')
    for e in cfg['images']:
        rezip(base, 'assets/p3patch/hud/' + e['png'], open(os.path.join(hd_dir, e['png']), 'rb').read())
    rezip(base, 'assets/p3patch/hud/hud.json', open(os.path.join(hd_dir, 'hud.json'), 'rb').read())
    print('patch_hud_images: %d image(s), %d colour layers' % (len(cfg['images']), len(table)))


if __name__ == '__main__':
    main(*sys.argv[1:3])

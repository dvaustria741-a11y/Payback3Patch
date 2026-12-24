#!/usr/bin/env python3
"""Adds the images listed in assets/hud/hud.json to the HUD. See docs/CUSTOM_HUD.md.
usage: patch_hud_images.py base.apk split_config.arm64_v8a.apk   (after patch_camera_btn.py; P3_HUD_IMAGES=0 disables)"""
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
import amct, patch_glyphs as G, patch_menu as M
FREE = (0, 1690, 1187, 358)                    # empty atlas area (asserted below)
SITES = ((0x201210, 'hook_a', 'cfg_prev_a'), (0x2011e4, 'hook_b', 'cfg_prev_b'))
SHOW = dict(foot=1, vehicle=2, both=3, scope=4, log=5)   # scope: drawn in the Scope button box (see tools/hud/hud.c)


def layers(path, height, ncol, rgb=None):
    im = Image.open(path).convert('RGBA')
    im = im.resize((max(1, round(im.width * height / im.height)), height), Image.LANCZOS)
    a = np.array(im); solid = a[..., 3] > 8
    assert solid.any(), path + ' is fully transparent'
    if rgb is not None:                      # one flat colour, smooth edges from the alpha channel
        v = int(rgb, 16); yield a[..., 3].copy(), (v >> 16 & 255) | (v & 0xff00) | (v & 255) << 16; return
    q = Image.fromarray(a[..., :3][solid].reshape(-1, 1, 3)).quantize(ncol, dither=Image.Dither.NONE)
    pal = np.array(q.getpalette()[:ncol * 3]).reshape(-1, 3)
    idx = np.full(solid.shape, -1); idx[solid] = np.array(q).ravel()
    order = sorted(set(idx[solid].tolist()), key=lambda i: -(idx == i).sum())   # biggest area drawn first
    for n, i in enumerate(order):
        own = idx == i; grow = own.copy()
        grow[1:] |= own[:-1]; grow[:-1] |= own[1:]; grow[:, 1:] |= own[:, :-1]; grow[:, :-1] |= own[:, 1:]
        mask = own | (grow & np.isin(idx, order[n + 1:]))                        # 1 px under later colours: no seams
        r, g, b = (int(v) for v in pal[i])
        yield np.where(mask, a[..., 3], 0).astype(np.uint8), r | g << 8 | b << 16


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
    img = np.frombuffer(raw, np.uint8).reshape(2048, 2048, 2).copy()
    fx, fy, fw, fh = FREE
    assert not img[fy:fy + fh, fx:fx + fw].any(), 'free atlas area is not empty'
    table, x, y, rowh = [], fx, fy, 0
    for e in cfg['images']:
        for mask, rgb in layers(os.path.join(ROOT, 'assets', 'hud', e['png']), int(e['height']), int(e.get('colors', 4)), e.get('rgb')):
            h, w = mask.shape
            if x + w + 4 > fx + fw: x, y, rowh = fx, y + rowh, 0
            assert x + w + 4 <= fx + fw and y + h + 4 <= fy + fh, 'atlas area full: use smaller images or fewer colours'
            img[y + 2:y + 2 + h, x + 2:x + 2 + w, 0] = mask   # luminance = alpha (like the stock art): 255 on transparent pixels showed as a solid box
            img[y + 2:y + 2 + h, x + 2:x + 2 + w, 1] = mask
            table.append(struct.pack('<ffHHHHII', e['dx'], e['dy'], x + 2, y + 2, w, h, rgb, SHOW[e['show']]))
            x += w + 4; rowh = max(rowh, h + 4)
    new = amct.encode(hd, img.tobytes()); amct.verify(new, img.tobytes())
    ent, _ = G.entries(dat); s, _e = ent[0x1a2]
    rw, rh, _o, rx, ry = struct.unpack_from('<HHbHH', dat, s)

    meta = json.load(open(os.path.join(ROOT, 'assets', 'hud_images.json')))
    code = bytearray(open(os.path.join(ROOT, 'assets', 'hud_images.bin'), 'rb').read())
    assert hashlib.sha1(code).hexdigest() == meta['sha1']
    with zipfile.ZipFile(split) as z:
        d = bytearray(z.read(M.LIB))
    assert M.w(d, 0x24f004) == 0xFC190FEE and M.w(d, 0x24f6b4) == 0x2F00E400, 'lib is not v3.0.5'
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

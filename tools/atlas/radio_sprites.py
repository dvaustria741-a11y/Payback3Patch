#!/usr/bin/env python3
"""Radio panel sprites for the FE.amct UI atlas (white masks tinted by the draw colour; the atlas pixel format is RGBA4444, see rgba4444.py; [lum, alpha] below = only alpha is used).

Built from assets/radio/panel.png (panel shape, header radio icon) and assets/radio/sheet.png (song rows, ON pill,
transport and close glyphs). Everything is converted to a white mask with the source alpha so the game's vertex colour
decides the final colour. build() -> (sprites, layout):
  sprites[name] = uint8 array (h, w, 2) [lum, alpha] including a 2 px transparent border
  layout[name]  = dict(x, y, w, h)   inner rect in atlas pixels (without the border), plus c (slice size) for 9-slice shapes
9-slice shapes are stored as (2c+1)x(2c+1): c columns/rows of each corner, one centre column/row that the draw code stretches.
"""
import os
import numpy as np
from PIL import Image
from scipy.ndimage import distance_transform_edt, label

HERE = os.path.dirname(os.path.abspath(__file__))
ART = os.path.join(HERE, '..', '..', 'assets', 'radio')
FREE = (0, 1690, 1329, 358)          # x, y, w, h of the empty atlas area (verified by patch_radio_atlas.py before writing)
PAD = 2
SCALE = 2                            # source art is reduced by this factor
CCAP = 48                            # max corner size of 9-slice shapes (after scaling)

SHEET_BOX = dict(row=(50, 179, 1105, 328), pill=(1205, 343, 1490, 462))
PANEL_BOX = (117, 212, 1555, 726)
ICON_BOX = dict(prev=(90, 705, 201, 824), play=(339, 701, 446, 826), pause=(584, 700, 688, 830),
                next=(855, 705, 965, 824), close=(1105, 707, 1220, 824), note=(1334, 687, 1458, 827))
RADIO_ICON_REGION = (160, 228, 285, 325)


def _load(n): return np.array(Image.open(os.path.join(ART, n)).convert('RGBA')).astype(np.float32) / 255.0


def _reduce(a):
    h, w = a.shape[:2]
    h2, w2 = h // SCALE * SCALE, w // SCALE * SCALE
    return a[:h2, :w2].reshape(h2 // SCALE, SCALE, w2 // SCALE, SCALE).mean(axis=(1, 3))


def _mask_img(m):
    m = np.clip(m, 0, 1)
    out = np.zeros(m.shape + (2,), np.uint8)
    out[..., 0] = 255
    out[..., 1] = np.round(m * 255).astype(np.uint8)
    return out


def _crop(img, box): x0, y0, x1, y1 = box; return img[y0:y1 + 1, x0:x1 + 1]


def _shape(img, box, ring_fn, band):
    c = _crop(img, box)
    a = np.clip(c[..., 3] / 0.99, 0, 1)
    inside = a > 0.5
    dist = distance_transform_edt(np.pad(inside, 1))[1:-1, 1:-1]
    r = np.where(dist <= band, ring_fn(c) * a, 0.0)
    return a, r


def _slice9(m):
    h, w = m.shape
    c = min(CCAP, (min(w, h) - 1) // 2)
    xs = list(range(0, c)) + [w // 2] + list(range(w - c, w))
    ys = list(range(0, c)) + [h // 2] + list(range(h - c, h))
    return m[np.ix_(ys, xs)], c


def _pad(la):
    out = np.zeros((la.shape[0] + 2 * PAD, la.shape[1] + 2 * PAD, 2), np.uint8)
    out[..., 0] = 255
    out[PAD:-PAD, PAD:-PAD] = la
    return out


def build():
    sheet, panel = _load('sheet.png'), _load('panel.png')
    sp, ex = {}, {}
    white = lambda c: np.clip((c[..., :3].max(axis=2) - 0.16) / (0.98 - 0.16), 0, 1)
    green = lambda c: np.clip((c[..., 1] - 0.2) / (0.82 - 0.2), 0, 1)
    for name, img, box, ring, band in (('panel', panel, PANEL_BOX, white, 11), ('row', sheet, SHEET_BOX['row'], white, 11),
                                       ('pill', sheet, SHEET_BOX['pill'], green, 11)):
        fill, rg = _shape(img, box, ring, band)
        for suffix, m in (('fill', fill), ('ring', rg)):
            s9, c = _slice9(_reduce(m))
            sp['%s_%s' % (name, suffix)] = _mask_img(s9)
            ex['%s_%s' % (name, suffix)] = c
    for name, box in ICON_BOX.items():
        c = _crop(sheet, box)
        sp[name] = _mask_img(_reduce(c[..., 3]))
    pill = _crop(sheet, SHEET_BOX['pill'])
    g = (pill[..., 1] > 0.7) & (pill[..., 0] < 0.2) & (pill[..., 3] > 0.9)
    lab, n = label(g)
    best = max(range(1, n + 1), key=lambda i: (lab == i).sum() if np.where(lab == i)[1].mean() > pill.shape[1] * 0.6 else -1)
    ys, xs = np.where(lab == best)
    dot = pill[ys.min() - 3:ys.max() + 4, xs.min() - 3:xs.max() + 4, 3] * 0
    sub = (lab[ys.min() - 3:ys.max() + 4, xs.min() - 3:xs.max() + 4] == best).astype(np.float32)
    sp['dot'] = _mask_img(_reduce(sub))
    x0, y0, x1, y1 = RADIO_ICON_REGION
    ic = panel[y0:y1 + 1, x0:x1 + 1]
    m = ic[..., 3] * np.clip((ic[..., :3].max(axis=2) - 0.3) / 0.6, 0, 1)
    ys, xs = np.where(m > 0.05)
    sp['radio'] = _mask_img(_reduce(m[ys.min():ys.max() + 1, xs.min():xs.max() + 1]))
    return pack(sp, ex)


def pack(sp, ex):
    fx, fy, fw, fh = FREE
    x, y, rowh = fx, fy, 0
    layout, placed = {}, {}
    for name in sorted(sp, key=lambda k: (-sp[k].shape[0], k)):
        la = _pad(sp[name]); h, w = la.shape[:2]
        if x + w > fx + fw: x, y, rowh = fx, y + rowh + 1, 0
        assert y + h <= fy + fh, 'sprites do not fit the free atlas area'
        placed[name] = (x, y, la)
        layout[name] = dict(x=x + PAD, y=y + PAD, w=w - 2 * PAD, h=h - 2 * PAD)
        if name in ex: layout[name]['c'] = ex[name]
        x += w + 1; rowh = max(rowh, h)
    return {k: v[2] for k, v in placed.items()}, layout, {k: (v[0], v[1]) for k, v in placed.items()}


if __name__ == '__main__':
    sprites, layout, pos = build()
    for k, v in sorted(layout.items()): print(k, v)
    canvas = Image.new('RGBA', (FREE[2], FREE[3]), (40, 40, 40, 255))
    for k, la in sprites.items():
        x, y = pos[k]
        im = Image.fromarray(np.dstack([la[..., 0]] * 3 + [la[..., 1]]))
        canvas.alpha_composite(im, (x - FREE[0], y - FREE[1]))
    canvas.save('/tmp/radio_sprites_preview.png')

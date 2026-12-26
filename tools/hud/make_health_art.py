#!/usr/bin/env python3
"""Cuts the health bar art out of assets/hud/src/bars_sheet.png (the heart row: dark disc with heart + outlined bar) and writes
assets/hud/health_frame.png, assets/hud/health_fill.png and assets/hud/hud.json (positions are computed here, not typed by hand).
 - the bar is shortened to LEN of its original length by cutting two plain stretches out of the outline (checked to be plain)
 - the frame gets a transparent margin so the disc and the outline never touch the image edge (no clipped heart disc)
 - both PNGs are written at the exact size they are drawn at (patch_hud_images.py then resizes by 1), so frame and fill share one scale
 - the fill is the inside of the bar plus 1 px under the outline on every side, so no gap shows (the frame is drawn over it)
Drawn height of the frame is H px, the pause button is 100; the fill is tinted FILL by hud.c and cropped to the health fraction."""
import json, os
import numpy as np
from PIL import Image
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
SCALE = 36 / 145          # atlas px per sheet px (same size as before)
LEN = 0.75                # bar length compared with the original
PAD = 7                   # transparent margin around the frame, final px
LIFT = 0.9                # moved up (toward the minimap) by this many pause-button heights
FILL = 'E58AA5'
OLD_DX, OLD_DY = 0.85, 4.2   # old top-left of the disc, pause-button widths / heights
a = np.array(Image.open(os.path.join(ROOT, 'assets', 'hud', 'src', 'bars_sheet.png')).convert('RGBA'))
a[a[..., 3] < 12] = 0
Y0, Y1, X0, X1 = 205, 354, 144, 1730          # tight crop of the heart row (disc 207..351, bar outline 330..1727)
t = a[Y0:Y1 + 1, X0:X1 + 1].copy(); m = t[..., 3] > 40
mid = (m.shape[0]) // 2
cols = np.where(m[mid])[0]; bx0 = int(cols[cols > 190].min()); bx1 = int(cols.max())     # bar outline, outer x
rows = np.where(m[:, bx0 + 300])[0]; by0, by1 = int(rows.min()), int(rows.max())          # outer y
ix0 = bx0
while m[mid, ix0]: ix0 += 1
ix1 = bx1
while m[mid, ix1]: ix1 -= 1
iy0 = by0
while m[iy0, bx0 + 300]: iy0 += 1
iy1 = by1
while m[iy1, bx0 + 300]: iy1 -= 1
div = [c for c in range(ix0, ix1) if m[mid, c]]; dv0, dv1 = min(div), max(div)               # divider line
print('sheet px (crop): bar outer x', bx0, bx1, 'y', by0, by1, 'inner x', ix0, ix1, 'y', iy0, iy1, 'divider', dv0, dv1)
cut = int(round((bx1 - bx0 + 1) * (1 - LEN) / 2))
c1 = (bx0 + dv0) // 2 - cut // 2; c2 = (dv1 + ix1) // 2 - cut // 2                              # slices in the middle of each half
for c in (c1, c2):
    seg = t[:, c - 8:c + cut + 8].astype(int)      # only straight outline here: every column looks like its neighbours (the art has slight noise)
    assert np.abs(seg - seg.mean(1, keepdims=True)).max() < 90, 'removed stretch is not plain at %d' % c
t = np.concatenate([t[:, :c1], t[:, c1 + cut:c2], t[:, c2 + cut:]], axis=1)
removed = lambda x: x - (cut if x >= c1 + cut else 0) - (cut if x >= c2 + cut else 0)
ix1 -= 2 * cut; bx1 -= 2 * cut
pad = int(round(PAD / SCALE))
t = np.pad(t, ((pad, pad), (pad, pad), (0, 0)))
ix0 += pad; ix1 += pad; iy0 += pad; iy1 += pad; bx0 += pad; by0 += pad
Hs, Ws = t.shape[:2]
H, W = round(Hs * SCALE), round(Ws * SCALE); sx, sy = W / Ws, H / Hs
frame = Image.fromarray(t).resize((W, H), Image.LANCZOS)
fa = np.array(frame); fa[fa[..., 3] < 12] = 0; frame = Image.fromarray(fa)
fx0 = int(np.floor(ix0 * sx)) - 1; fx1 = int(np.ceil((ix1 + 1) * sx)) + 1
fy0 = int(np.floor(iy0 * sy)) - 2; fy1 = int(np.ceil((iy1 + 1) * sy)) + 2   # 2 px under the outline top and bottom (was 1): still hidden by the frame, covers the whole inside
fill = Image.fromarray(np.full((fy1 - fy0, fx1 - fx0, 4), 255, np.uint8))
frame.save(os.path.join(ROOT, 'assets', 'hud', 'health_frame.png')); fill.save(os.path.join(ROOT, 'assets', 'hud', 'health_fill.png'))
dx = OLD_DX - PAD / 100.0; dy = OLD_DY - LIFT - PAD / 100.0
cfg = {'images': [
    {'png': 'health_fill.png', 'height': fill.height, 'dx': round(dx + fx0 / 100.0, 4), 'dy': round(dy + fy0 / 100.0, 4), 'show': 'health_fill', 'rgb': FILL},
    {'png': 'health_frame.png', 'height': H, 'dx': round(dx, 4), 'dy': round(dy, 4), 'show': 'health_frame'}]}
json.dump(cfg, open(os.path.join(ROOT, 'assets', 'hud', 'hud.json'), 'w'), indent=2); open(os.path.join(ROOT, 'assets', 'hud', 'hud.json'), 'a').write('\n')
print('frame', W, 'x', H, '| fill', fill.width, 'x', fill.height, 'at', fx0, fy0, 'inside frame (inner y %.2f..%.2f)' % (iy0 * sy, (iy1 + 1) * sy))
print(json.dumps(cfg))

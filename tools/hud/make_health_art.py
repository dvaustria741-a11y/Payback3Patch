#!/usr/bin/env python3
"""Cuts the health bar art out of assets/hud/src/bars_sheet.png (the heart row: dark disc with heart + outlined bar):
assets/hud/health_frame.png = heart disc + bar outline (transparent inside), assets/hud/health_fill.png = a plain white rectangle the size of the bar's inside.
The fill is drawn tinted #E58AA5 and cropped to the health fraction (tools/hud/hud.c, show 5); the frame (show 6) is drawn over it.
Prints dx/dy of the fill relative to the frame in frame pixels for hud.json."""
import os
import numpy as np
from PIL import Image
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
im = Image.open(os.path.join(ROOT, 'assets', 'hud', 'src', 'bars_sheet.png')).convert('RGBA'); a = np.array(im); m = a[..., 3] > 40
Y0, Y1, X0, X1 = 207, 351, 146, 1727
frame = a[Y0:Y1 + 1, X0:X1 + 1]; fm = m[Y0:Y1 + 1, X0:X1 + 1]
row = fm[(Y1 - Y0) // 2]; cols = np.where(row)[0]
bar_left = next(c for i, c in enumerate(cols[:-1]) if cols[i + 1] - c > 5) + 0   # end of the disc
disc_end = bar_left; bar_cols = cols[cols > disc_end + 5]
bx0, bx1 = int(bar_cols.min()), int(bar_cols.max())
col = fm[:, bx0 + 200]; rows = np.where(col)[0]; by0, by1 = int(rows.min()), int(rows.max())
inner_x0 = bx0
while fm[(by0 + by1) // 2, inner_x0]: inner_x0 += 1
inner_x1 = bx1
while fm[(by0 + by1) // 2, inner_x1]: inner_x1 -= 1
inner_y0 = by0
while fm[inner_y0, bx0 + 200]: inner_y0 += 1
inner_y1 = by1
while fm[inner_y1, bx0 + 200]: inner_y1 -= 1
print('frame', frame.shape[1], 'x', frame.shape[0], 'inner x', inner_x0, inner_x1, 'y', inner_y0, inner_y1)
Image.fromarray(frame).save(os.path.join(ROOT, 'assets', 'hud', 'health_frame.png'))
w, h = inner_x1 - inner_x0 + 1, inner_y1 - inner_y0 + 1
Image.fromarray(np.full((h, w, 4), 255, np.uint8)).save(os.path.join(ROOT, 'assets', 'hud', 'health_fill.png'))
print('fill', w, 'x', h, 'offset in frame px', inner_x0, inner_y0)

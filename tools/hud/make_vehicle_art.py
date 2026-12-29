#!/usr/bin/env python3
"""Cuts the vehicle health bar art (assets/hud/src/vehicle_bar_src.png: dark disc with a car + red outlined bar, transparent background)
into assets/hud/vehicle_frame.png and adds / updates its entry in assets/hud/hud.json.
The frame has EXACTLY the size and layout of assets/hud/health_frame.png (same canvas, disc box, bar box), so the vehicle bar is the same size as the health bar;
hud.c draws the vehicle fill with the health_fill layer (same inside-of-bar geometry), moved down by (vehicle_frame.dy - health_frame.dy).
Position: directly below the health bar (GAP px of empty space between the two visible bars). Run after make_health_art.py."""
import json, os
import numpy as np
from PIL import Image
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
HUD = os.path.join(ROOT, 'assets', 'hud')
GAP = 6
src = np.array(Image.open(os.path.join(HUD, 'src', 'vehicle_bar_src.png')).convert('RGBA'))
hf = Image.open(os.path.join(HUD, 'health_frame.png')).convert('RGBA'); h = np.array(hf); hm = h[..., 3] > 40
cols = np.where(hm.any(0))[0]; gap = np.where(np.diff(cols) > 1)[0]; assert len(gap) == 1, 'health frame: expected disc + bar'
d0, d1, b0, b1 = int(cols[0]), int(cols[gap[0]]), int(cols[gap[0] + 1]), int(cols[-1])        # disc x range, bar x range (health frame px)
dy = np.where(hm[:, d0:d1 + 1].any(1))[0]; by = np.where(hm[:, b0:b1 + 1].any(1))[0]
dy0, dy1, by0, by1 = int(dy[0]), int(dy[-1]), int(by[0]), int(by[-1])
m = src[..., 3] > 40; sc = np.where(m.any(0))[0]; sg = np.where(np.diff(sc) > 1)[0]; assert len(sg) == 1, 'source art: expected disc + bar'
sd0, sd1, sb0, sb1 = int(sc[0]), int(sc[sg[0]]), int(sc[sg[0] + 1]), int(sc[-1])
sdy = np.where(m[:, sd0:sd1 + 1].any(1))[0]; sby = np.where(m[:, sb0:sb1 + 1].any(1))[0]
disc = Image.fromarray(src[sdy[0]:sdy[-1] + 1, sd0:sd1 + 1]).resize((d1 - d0 + 1, dy1 - dy0 + 1), Image.LANCZOS)
bar = Image.fromarray(src[sby[0]:sby[-1] + 1, sb0:sb1 + 1]).resize((b1 - b0 + 1, by1 - by0 + 1), Image.LANCZOS)
out = Image.new('RGBA', hf.size, (0, 0, 0, 0)); out.paste(disc, (d0, dy0)); out.paste(bar, (b0, by0))
a = np.array(out); a[a[..., 3] < 12] = 0; out = Image.fromarray(a)
out.save(os.path.join(HUD, 'vehicle_frame.png'))
cfgp = os.path.join(HUD, 'hud.json'); cfg = json.load(open(cfgp))
fr = next(e for e in cfg['images'] if e['show'] == 'health_frame')
step = round((dy1 - dy0 + 1 + GAP) / 100.0, 4)              # pause button = 100 px
ent = {'png': 'vehicle_frame.png', 'height': fr['height'], 'dx': fr['dx'], 'dy': round(fr['dy'] + step, 4), 'show': 'vehicle_frame'}
cfg['images'] = [e for e in cfg['images'] if e['show'] != 'vehicle_frame']
cfg['images'].insert(cfg['images'].index(fr) + 1, ent)    # draw order: health fill, health frame, vehicle frame (hud.c draws the vehicle fill with the health fill layer, under the frames)
json.dump(cfg, open(cfgp, 'w'), indent=2); open(cfgp, 'a').write('\n')
print('disc', (d0, d1, dy0, dy1), 'bar', (b0, b1, by0, by1), 'size', out.size, 'entry', ent)

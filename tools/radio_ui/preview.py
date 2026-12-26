#!/usr/bin/env python3
"""Python copy of the radio_ui.c draw code: renders the strip onto a screenshot to check the layout without the game.
usage: preview.py out.png [background.jpg] [W H]   (text is drawn with a stand-in font, not the game's)"""
import os, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import make_sprites as MS


def render(out, bg=None, W=2400, H=1080, active=True, cur=12, n=54, st=7, frame=0, e=1.0):
    sp, meta = MS.build(); Lo = MS.layout(meta)
    img = Image.open(bg).convert('RGBA').resize((W, H)) if bg else Image.new('RGBA', (W, H), (90, 100, 90, 255))
    k = min(H / 941.0, W * 0.96 / MS.PW); f = k / MS.S
    ox = round((W - MS.PW * k) / 2); oy = MS.PTOP * k
    fp = '/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf'
    font = ImageFont.truetype(fp, int(26 * k)) if os.path.exists(fp) else ImageFont.load_default()
    dr = ImageDraw.Draw(img)

    def blit(n_, x0, y0, x1, y1, a):
        x0, y0, x1, y1 = [int(v + 0.5) for v in (x0, y0, x1, y1)]
        if x1 <= x0 or y1 <= y0: return
        arr = sp[n_].copy(); arr[..., 3] = (arr[..., 3] * a).astype(np.uint8)
        im = Image.fromarray(arr).convert('RGBa').resize((x1 - x0, y1 - y0), Image.BILINEAR).convert('RGBA')
        img.alpha_composite(im, (x0, y0))

    def fix(n_, x, y, a=1.0): blit(n_, x, y, x + meta[n_]['w'] * f, y + meta[n_]['h'] * f, a * e)

    def text(t, x, cy, col=(255, 255, 255), centre=False):
        w = dr.textlength(t, font=font)
        dr.text((x - (w / 2 if centre else 0), cy - 19 * k), t, font=font, fill=col + (int(255 * e),))

    L = lambda key: Lo[key] * k
    blit('fade', 0, 0, W, (MS.PTOP + MS.PH + 120) * k, 0.9 * e)
    for j in range(5):
        idx = cur - 2 + j
        if not (0 <= idx < n): continue
        tx, ty = ox + L('TILE_X') + j * L('TILE_STEP'), oy + L('TILE_Y')
        hot = active and j == 2
        fix('cover', tx + L('COVER_IN'), ty + L('COVER_IN'), 1.0 if hot else .55)
        fix('tile_sel' if hot else 'tile', tx, ty, 1.0 if hot else .55)
        fix('badge', tx + L('BADGE_X'), ty + L('BADGE_Y'), 1.0 if hot else .8)
        text(str(idx + 1), tx + (Lo['BADGE_X'] + meta['badge']['w'] / MS.S / 2) * k, ty + (Lo['BADGE_Y'] + meta['badge']['h'] / MS.S / 2) * k, (24, 24, 28), True)
    fix('arrow_l', ox + L('AL_X'), oy + L('ARR_Y')); fix('arrow_r', ox + L('AR_X'), oy + L('ARR_Y'))
    bx, by, bw = ox + L('BAR_X'), oy + L('BAR_Y'), L('BAR_W')
    m = meta['track']; c = m['cap']; dc = c * f; y1 = by + m['h'] * f
    blit('track', bx, by, bx + dc, y1, .9 * e)  # (caps approximated by whole-sprite stretch in the preview)
    img.alpha_composite(Image.new('RGBA', (1, 1)), (0, 0))
    tr = Image.fromarray(sp['track']).convert('RGBa').resize((int(bw), int(m['h'] * f)), Image.BILINEAR).convert('RGBA'); img.alpha_composite(tr, (int(bx), int(by)))
    if active:
        t = cur / (n - 1); fix('seg', bx + (bw - meta['seg']['w'] * f) * t, by)
    ly = oy + L('LABEL_Y')
    text('RADIO', ox + 24 * k, ly, (215, 217, 222))
    text('STATION', ox + (Lo['DISC_X'] + Lo['DISC_W'] / 2) * k, ly, (215, 217, 222), True)
    text('CLOSE', ox + (Lo['CLOSE_X'] + Lo['CLOSE_W'] / 2) * k, ly, (215, 217, 222), True)
    fix('sw_on' if active else 'sw_off', ox + L('SW_X'), oy + L('SW_Y'))
    fix('knob', ox + (Lo['KNOB_ON_X'] if active else Lo['KNOB_OFF_X']) * k, oy + L('KNOB_Y'))
    fix('disc', ox + L('DISC_X'), oy + L('DISC_Y'), 1.0 if active else .5)
    fix('close', ox + L('CLOSE_X'), oy + L('CLOSE_Y'))
    title = 'Whiskey on the Dashboard' if active else 'RADIO OFF'
    cx, ty = ox + L('CX'), oy + L('TITLE_Y')
    text(title, cx, ty, centre=True)
    if active: fix('eq%d' % (1 + ((frame >> 3) & 3)), cx - dr.textlength(title, font=font) / 2 - meta['eq1']['w'] * f - 12 * k, ty - meta['eq1']['h'] * f / 2)
    text(('STATION %d   -   %d / %d' % (st - 3, cur + 1, n)) if active else 'TAP THE SWITCH TO TURN ON', cx, oy + L('SUB_Y'), (215, 217, 222), True)
    img.convert('RGB').save(out)


if __name__ == '__main__':
    a = sys.argv
    render(a[1], a[2] if len(a) > 2 else None, *(int(v) for v in a[3:5]) if len(a) > 4 else ())

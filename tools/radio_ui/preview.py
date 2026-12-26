#!/usr/bin/env python3
"""Python copy of the radio_ui.c draw code: renders the panel onto a screenshot to check the layout without the game.
usage: preview.py out.png [background.jpg] [W H]   (text is drawn with a stand-in font, not the game's)"""
import os, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import make_sprites as MS

SONGS = ["Breathing You In", "Emo Hair", "Here's To Tonight", "Hold Up", "I Can't Hold On", "I'm Free", "Just Hold On"]


def render(out, bg=None, W=2400, H=1080, active=True, cur=0, top=0, frame=0, pressed=None):
    sp, meta, Lo = MS.write_header(os.devnull) if False else (*MS.build(), None)
    Lo = MS.layout(meta)
    img = Image.open(bg).convert('RGBA').resize((W, H)) if bg else Image.new('RGBA', (W, H), (60, 70, 80, 255))
    k = H / 941.0; f = k / MS.S
    ox = round((W - MS.PW * k) / 2); oy = 215 * k
    font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', int(24 * k)) if os.path.exists('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf') else ImageFont.load_default()
    dr = ImageDraw.Draw(img)

    def blit(n, sx, sy, sw, sh, x0, y0, x1, y1):
        x0, y0, x1, y1 = [int(v + 0.5) for v in (x0, y0, x1, y1)]
        if x1 <= x0 or y1 <= y0: return
        a = sp[n][int(sy):int(sy + sh), int(sx):int(sx + sw)]
        im = Image.fromarray(a).convert('RGBa').resize((x1 - x0, y1 - y0), Image.BILINEAR).convert('RGBA')
        img.alpha_composite(im, (x0, y0))

    def fix(n, x, y): blit(n, 0, 0, meta[n]['w'], meta[n]['h'], x, y, x + meta[n]['w'] * f, y + meta[n]['h'] * f)

    def h3(n, x, y, w):
        m = meta[n]; c = m['cap']; dc = min(c * f, w / 2); y1 = y + m['h'] * f
        blit(n, 0, 0, c, m['h'], x, y, x + dc, y1); blit(n, c, 0, 1, m['h'], x + dc, y, x + w - dc, y1); blit(n, m['w'] - c, 0, c, m['h'], x + w - dc, y, x + w, y1)

    def v3(n, x, y, h):
        m = meta[n]; c = m['cap']; dc = min(c * f, h / 2); x1 = x + m['w'] * f
        blit(n, 0, 0, m['w'], c, x, y, x1, y + dc); blit(n, 0, c, m['w'], 1, x, y + dc, x1, y + h - dc); blit(n, 0, m['h'] - c, m['w'], c, x, y + h - dc, x1, y + h)

    def text(t, col, x, cy, centre=False):
        cy_px = cy - 14 * k
        w = dr.textlength(t, font=font)
        dr.text((x - (w / 2 if centre else 0), cy_px), t, font=font, fill=col)

    m = meta['body']; x, y, w, h = ox, oy, MS.PW * k, MS.PH * k
    xs = [x, x + m['cl'] * f, x + w - m['cr'] * f, x + w]; ys = [y, y + m['ct'] * f, y + h - m['cb'] * f, y + h]
    sx = [0, m['cl'], m['cl'] + 1, m['w']]; sy = [0, m['ct'], m['ct'] + 1, m['h']]
    for j in range(3):
        for i in range(3): blit('body', sx[i], sy[j], sx[i + 1] - sx[i], sy[j + 1] - sy[j], xs[i], ys[j], xs[i + 1], ys[j + 1])
    P = lambda n: n + ('_p' if pressed == n else '')
    fix('logo', ox + Lo['LOGO_X'] * k, oy + Lo['LOGO_Y'] * k)
    fix('btn_close', ox + Lo['CLOSE_X'] * k, oy + Lo['CLOSE_Y'] * k)
    h3('sw_on' if active else 'sw_off', ox + Lo['SW_X'] * k, oy + Lo['SW_Y'] * k, Lo['SW_W'] * k)
    fix('knob_green' if active else 'knob_white', ox + (Lo['KNOB_ON_X'] if active else Lo['KNOB_OFF_X']) * k, oy + Lo['KNOB_Y'] * k)
    cyw = oy + (Lo['SW_Y'] + meta['sw_off']['h'] / MS.S / 2) * k
    text('ON' if active else 'OFF', (30, 215, 96) if active else (170, 172, 178), ox + (Lo['SW_X'] + (14 if active else 52)) * k, cyw)
    h3('card', ox + Lo['CARD_X'] * k, oy + Lo['CARD_Y'] * k, Lo['CARD_W'] * k)
    fix('vinyl', ox + Lo['VINYL_X'] * k, oy + Lo['VINYL_Y'] * k)
    cy = Lo['CARD_Y'] + meta['card']['h'] / MS.S / 2
    text('STATION 1' if active else 'RADIO OFF', (170, 172, 178), ox + 98 * k, oy + (cy - 16) * k)
    text(SONGS[cur] if active else 'NONE', (255, 255, 255), ox + 98 * k, oy + (cy + 16) * k)
    fix(P('btn_prev'), ox + Lo['PREV_X'] * k, oy + Lo['BTN_Y'] * k); fix(P('btn_next'), ox + Lo['NEXT_X'] * k, oy + Lo['BTN_Y'] * k)
    h3(P('btn_station'), ox + Lo['ST_X'] * k, oy + Lo['BTN_Y'] * k, Lo['ST_W'] * k)
    text('STATION', (255, 255, 255), ox + (Lo['ST_X'] + (Lo['ST_W'] - 50) / 2) * k, oy + (Lo['BTN_Y'] + meta['btn_station']['h'] / MS.S / 2) * k, True)
    text('PLAYLIST', (170, 172, 178), ox + 26 * k, oy + Lo['PL_Y'] * k)
    tw = dr.textlength('PLAYLIST', font=font); lx = ox + 26 * k + tw + 12 * k
    h3('hline', lx, oy + Lo['PL_Y'] * k - 1.5 * f, ox + 918 * k - lx)
    for r in range(5):
        idx = top + r
        if idx >= len(SONGS): break
        ry = oy + (Lo['LIST_Y'] + r * Lo['ROW_STEP']) * k; rx = ox + Lo['LIST_X'] * k; sel = active and idx == cur
        h3('row_selected' if sel else 'row_idle', rx, ry, Lo['LIST_W'] * k)
        text('%02d' % (idx + 1), (255, 140, 0) if sel else (170, 172, 178), rx + 28 * k, ry + Lo['ROW_H'] * k / 2)
        if sel: fix('eq%d' % (1 + ((frame >> 3) & 3)), rx + 84 * k, ry + (Lo['ROW_H'] * k - meta['eq1']['h'] * f) / 2)
        text(SONGS[idx], (255, 255, 255), rx + 112 * k, ry + Lo['ROW_H'] * k / 2)
    fix(P('btn_up'), ox + Lo['COL_X'] * k, oy + Lo['UP_Y'] * k); fix(P('btn_down'), ox + Lo['COL_X'] * k, oy + Lo['DOWN_Y'] * k)
    gx, gy, gh = ox + Lo['GROOVE_X'] * k, oy + Lo['GROOVE_Y'] * k, Lo['GROOVE_H'] * k
    v3('groove', gx, gy, gh)
    n = len(SONGS); th = max(26 * k, gh * 5 / n); v3('thumb', gx + (meta['groove']['w'] - meta['thumb']['w']) / 2 * f, gy + (gh - th) * top / (n - 5), th)
    img.convert('RGB').save(out)


if __name__ == '__main__':
    render(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)

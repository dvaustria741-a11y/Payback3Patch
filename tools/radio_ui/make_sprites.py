#!/usr/bin/env python3
"""Radio panel sprites for the UI atlas (FE.amct), made from the art in assets/radio_v2/ (cut from the ChatGPT sheets).

The sprites are stored true colour (RGBA4444, see tools/atlas/rgba4444.py) at SPR_S atlas pixels per design unit; the C code (radio_ui.c)
draws them with a white vertex colour by borrowing the pause glyph's table entry, the same way tools/hud/hud.c does.
  kind 'fix'  drawn 1:1 (scaled by the screen factor)
  kind 'h3'   left cap | one stretched column | right cap   (rows, card, switch track, station button, hline)
  kind 'v3'   top cap / one stretched row / bottom cap     (scroll groove, scroll thumb)
  kind 'n9'   9-slice with 4 different caps                (panel body)
Run `python3 tools/radio_ui/make_sprites.py` to regenerate tools/radio_ui/sprites.h (done by build.py). Also exports build() and pack()
for scripts/patch_radio_ui.py, and render_preview() (a Python copy of the draw code, used to check the layout without the game).
"""
import os, sys
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ART = os.path.join(HERE, '..', '..', 'assets', 'radio_v2')
S = 1.15                      # atlas px per design unit (the panel is 940 x 456 design units; the game scales it by H / 941)
PW, PH = 940.0, 456.0
FREE = (0, 1752, 1187, 296)   # x, y, w, h of the empty atlas area used for these sprites (below the HUD images, left of the Scope icon column; asserted by the patcher)
PAD = 2


def _load(n): return Image.open(os.path.join(ART, n + '.png')).convert('RGBA')


def _rs(im, w, h):
    """Resize with premultiplied alpha so edges get no dark fringe."""
    w, h = max(1, int(round(w))), max(1, int(round(h)))
    return np.array(im.convert('RGBa').resize((w, h), Image.LANCZOS).convert('RGBA'))


def _arr(im): return np.array(im)


def _h3(a, cap):
    w = a.shape[1]
    return np.concatenate([a[:, :cap], a[:, w // 2:w // 2 + 1], a[:, w - cap:]], axis=1)


def _v3(a, cap):
    h = a.shape[0]
    return np.concatenate([a[:cap], a[h // 2:h // 2 + 1], a[h - cap:]], axis=0)


def _mask(a, lo=30, hi=200):
    """Light-on-dark art -> white with alpha from brightness."""
    lum = a[..., :3].max(axis=2).astype(np.float32)
    al = np.clip((lum - lo) / (hi - lo), 0, 1) * (a[..., 3] / 255.0)
    out = np.zeros(a.shape, np.uint8); out[..., :3] = 255; out[..., 3] = np.round(al * 255)
    return out


def build():
    """-> (sprites {name: RGBA uint8}, meta {name: dict(kind, w, h, caps...)}), all at atlas scale."""
    sp, meta = {}, {}

    def put(name, arr, kind='fix', **caps):
        sp[name] = arr; meta[name] = dict(kind=kind, w=arr.shape[1], h=arr.shape[0], **caps)

    # ---- panel body (9-slice), card, groove, hline, logo: all from panel.png (the sheet crop is 1370 x 707)
    p = _arr(_load('panel')); orig = p.copy()
    fill = p[400, 600].copy()
    for x0, y0, x1, y1 in ((40, 18, 700, 104), (22, 124, 1012, 254), (36, 262, 1342, 304), (1300, 300, 1346, 692)):
        p[y0:y1, x0:x1] = fill
    W, H = int(round(PW * S)), int(round(PH * S))
    b = _rs(Image.fromarray(p), W, H)
    L, R, T, B = 36, 36, 90, 36
    cols = np.concatenate([b[:, :L], b[:, W // 2:W // 2 + 1], b[:, W - R:]], axis=1)
    my = T + (H - T - B) // 2
    body = np.concatenate([cols[:T], cols[my:my + 1], cols[H - B:]], axis=0)
    put('body', body, 'n9', cl=L, cr=R, ct=T, cb=B)

    put('logo', _mask(_rs(Image.fromarray(orig[20:102, 44:432]), 388 * 0.76, 82 * 0.76)), 'fix')

    card = orig[131:247, 30:1005]
    ch = 72.2 * S
    cw = card.shape[1] * ch / card.shape[0]
    put('card', _h3(_rs(Image.fromarray(card), cw, ch), 26), 'h3', cap=26)

    gv = orig[310:672, 1308:1337]
    gw = 14 * S
    put('groove', _v3(_rs(Image.fromarray(gv), gw, gv.shape[0] * gw / gv.shape[1]), 8), 'v3', cap=8)

    line = np.zeros((3, 9, 4), np.uint8); line[..., :3] = 215
    line[0, :, 3] = 110; line[1, :, 3] = 255; line[2, :, 3] = 110
    put('hline', line, 'h3', cap=4)

    # ---- rows (3-slice, 46 px tall)
    for n in ('row_idle', 'row_selected', 'row_pressed'):
        im = _load(n); rh = 40 * S
        put(n, _h3(_rs(im, im.width * rh / im.height, rh), 30), 'h3', cap=30)

    # ---- buttons (idle, pressed)
    sizes = dict(prev=(76, 72), next=(76, 72), close=(58, 57), up=(64, 63), down=(64, 63))
    for n, (w, h) in sizes.items():
        put('btn_' + n, _rs(_load(n), w, h)); put('btn_' + n + '_p', _rs(_load(n + '_p'), w, h))
    for suf in ('', '_p'):
        im = _load('station' + suf); h = 72
        put('btn_station' + suf, _h3(_rs(im, im.width * h / im.height, h), 56), 'h3', cap=56)

    # ---- switch, knob, thumb, equalizer, disc
    for n in ('off', 'on'):
        put('sw_' + n, _h3(_rs(_load('switch_track_' + n), 138, 46), 24), 'h3', cap=24)
    put('knob_white', _rs(_load('knob_white'), 37, 37)); put('knob_green', _rs(_load('knob_green'), 37, 37))
    th = _load('thumb_orange')
    put('thumb', _v3(_rs(th, 14, 60), 8), 'v3', cap=8)
    for i in range(1, 5):
        e = _load('eq_%d' % i); cv = Image.new('RGBA', (190, 175), (0, 0, 0, 0))
        cv.alpha_composite(e, ((190 - e.width) // 2, 175 - e.height))
        put('eq%d' % i, _rs(cv, 34, 31))
    put('vinyl', _rs(_load('vinyl'), 64, 64))
    return sp, meta


ORDER = ['body', 'logo', 'card', 'groove', 'hline', 'row_idle', 'row_selected', 'row_pressed',
         'btn_prev', 'btn_prev_p', 'btn_next', 'btn_next_p', 'btn_close', 'btn_close_p', 'btn_up', 'btn_up_p', 'btn_down', 'btn_down_p',
         'btn_station', 'btn_station_p', 'sw_off', 'sw_on', 'knob_white', 'knob_green', 'thumb', 'eq1', 'eq2', 'eq3', 'eq4', 'vinyl']


def pack(sp):
    """Shelf packing into FREE with PAD transparent pixels around each sprite -> {name: (x, y)} of the sprite's own top-left corner."""
    fx, fy, fw, fh = FREE
    x, y, rowh, pos = fx, fy, 0, {}
    for n in sorted(sp, key=lambda k: (-sp[k].shape[0], k)):
        h, w = sp[n].shape[:2]
        if x + w + 2 * PAD > fx + fw: x, y, rowh = fx, y + rowh, 0
        assert y + h + 2 * PAD <= fy + fh, 'radio sprites do not fit the free atlas area'
        pos[n] = (x + PAD, y + PAD); x += w + 2 * PAD; rowh = max(rowh, h + 2 * PAD)
    return pos


# ---------------------------------------------------------------- layout (design units, panel top-left = 0,0); shared with radio_ui.c through sprites.h
def layout(meta):
    d = lambda n, k='w': meta[n][k] / S
    Lo = {}
    Lo['LOGO_X'], Lo['LOGO_Y'] = 30.0, 12.0
    Lo['CLOSE_X'] = PW - 22 - d('btn_close'); Lo['CLOSE_Y'] = (72.2 - d('btn_close', 'h')) / 2
    SWW = 138 / S; Lo['SW_W'] = SWW
    Lo['SW_X'] = Lo['CLOSE_X'] - 14 - SWW; Lo['SW_Y'] = (72.2 - d('sw_off', 'h')) / 2
    Lo['KNOB_Y'] = Lo['SW_Y'] + (d('sw_off', 'h') - d('knob_white')) / 2
    Lo['KNOB_ON_X'] = Lo['SW_X'] + SWW - 4 - d('knob_white'); Lo['KNOB_OFF_X'] = Lo['SW_X'] + 4
    Lo['CARD_X'], Lo['CARD_Y'], Lo['CARD_W'] = 22.0, 88.0, 520.0
    cy = Lo['CARD_Y'] + d('card', 'h') / 2
    Lo['VINYL_X'] = 30.0; Lo['VINYL_Y'] = cy - d('vinyl') / 2
    Lo['PREV_X'] = Lo['CARD_X'] + Lo['CARD_W'] + 12.0; Lo['BTN_Y'] = cy - d('btn_prev', 'h') / 2
    Lo['NEXT_X'] = Lo['PREV_X'] + d('btn_prev') + 8
    Lo['ST_X'] = Lo['NEXT_X'] + d('btn_next') + 8; Lo['ST_W'] = 918.0 - Lo['ST_X']
    Lo['LIST_X'], Lo['LIST_Y'], Lo['ROW_H'], Lo['ROW_STEP'], Lo['LIST_W'] = 22.0, 200.0, 40.0, 48.0, 832.0
    Lo['COL_X'] = 862.0
    Lo['UP_Y'] = Lo['LIST_Y']; Lo['DOWN_Y'] = Lo['LIST_Y'] + 4 * Lo['ROW_STEP'] + Lo['ROW_H'] - d('btn_down', 'h')
    Lo['GROOVE_X'] = Lo['COL_X'] + (d('btn_up') - d('groove')) / 2
    Lo['GROOVE_Y'] = Lo['UP_Y'] + d('btn_up', 'h') + 8; Lo['GROOVE_H'] = Lo['DOWN_Y'] - 8 - Lo['GROOVE_Y']
    Lo['PL_Y'] = 182.0
    return Lo


def write_header(path=None):
    sp, meta = build()
    Lo = layout(meta)
    names = ['SP_' + n.upper() for n in ORDER]
    out = ['/* Generated by tools/radio_ui/make_sprites.py. Do not edit. */', '#define SPR_S %sf' % S, 'enum { %s, SP_COUNT };' % ', '.join(names)]
    for key in ('w', 'h'):
        out.append('static const short SPR_%s[SP_COUNT] = { %s };' % (key.upper(), ', '.join(str(meta[n][key]) for n in ORDER)))
    out.append('static const short SPR_CAP[SP_COUNT] = { %s };' % ', '.join(str(meta[n].get('cap', 0)) for n in ORDER))
    m = meta['body']; out.append('#define BODY_CL %d\n#define BODY_CR %d\n#define BODY_CT %d\n#define BODY_CB %d' % (m['cl'], m['cr'], m['ct'], m['cb']))
    for k, v in Lo.items(): out.append('#define %s %.2ff' % (k, v))
    open(path or os.path.join(HERE, 'sprites.h'), 'w').write('\n'.join(out) + '\n')
    return sp, meta, Lo


if __name__ == '__main__':
    sp, meta, Lo = write_header()
    pos = pack(sp)
    print('%d sprites, %d px of atlas; layout %s' % (len(sp), sum(a.shape[0] * a.shape[1] for a in sp.values()), {k: round(v, 1) for k, v in Lo.items()}))

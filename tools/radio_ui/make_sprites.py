#!/usr/bin/env python3
"""Radio strip sprites for the UI atlas (FE.amct), cut from the ChatGPT sheets in assets/radio_v3/ (sheet.png = UI parts with real alpha, cover.png = the one album cover).

v3 layout (GTA-style top strip): a dark top fade behind everything, five square tiles that all show the same cover (the current song's frame is white), arrows,
a thin position bar, the song title, an ON/OFF switch, a "next station" disc and a close button. Everything is drawn with vertex-colour alpha so parts are see-through.
The sprites are stored true colour (RGBA4444, see tools/atlas/rgba4444.py) at S atlas pixels per design unit; radio_ui.c draws them by borrowing the pause glyph's
table entry (same trick as tools/hud/hud.c). Run `python3 tools/radio_ui/make_sprites.py` to regenerate sprites.h (build.py does it too).
Exports build() / pack() / layout() / write_header() for scripts/patch_radio_ui.py, build.py, preview.py and test_patch.py.
"""
import os
import numpy as np
from PIL import Image
from scipy import ndimage as ndi

HERE = os.path.dirname(os.path.abspath(__file__))
ART = os.path.join(HERE, '..', '..', 'assets', 'radio_v3')
S = 1.15                      # atlas px per design unit (the game scales design units by screen height / 941)
PW, PH = 940.0, 236.0         # strip size in design units
PTOP = 26.0                   # strip top, design units from the screen top
FREE = (0, 1752, 1187, 140)   # x, y, w, h of the empty atlas area used for these sprites (asserted empty by the patcher); the sprites use rows 1752..1884, patch_hud_images.py keeps the rows below for the HUD images (RADIO_ROWS there)
PAD = 2
TILE = 92.0


def _sheet(): return np.array(Image.open(os.path.join(ART, 'sheet.png')).convert('RGBA'))


def _rs(a, w, h):
    """Resize an RGBA array with premultiplied alpha (no dark fringes)."""
    w, h = max(1, int(round(w))), max(1, int(round(h)))
    return np.array(Image.fromarray(a).convert('RGBa').resize((w, h), Image.LANCZOS).convert('RGBA'))


def _crop(a, x0, y0, x1, y1): return a[y0:y1, x0:x1].copy()


def _tight(a, thr=12):
    ys, xs = np.where(a[..., 3] > thr)
    return a[ys.min():ys.max() + 1, xs.min():xs.max() + 1].copy()


def _carve(a):
    """Tile frame: make the translucent dark interior fully transparent (so the cover shows undimmed), keep the border."""
    t = a.copy()
    fill = (t[..., 3] > 100) & (t[..., 3] < 225) & (t[..., :3].max(2) < 70)
    l, _ = ndi.label(fill)
    t[l == l[t.shape[0] // 2, t.shape[1] // 2], 3] = 0
    t[t[..., 3] < 40, 3] = 0
    return t


def _bars(a):
    """The 4 equalizer bars of the sheet -> list of arrays (left to right)."""
    box = a[716:860, 930:1230]
    cols = (box[..., 3] > 40).any(axis=0)
    l, n = ndi.label(cols)
    return [_tight(box[:, l == i][:, :]) if False else _tight(box[:, np.where(l == i)[0].min():np.where(l == i)[0].max() + 1]) for i in range(1, n + 1)]


def build():
    """-> (sprites {name: RGBA uint8 array}, meta {name: dict(kind, w, h, cap)}), at atlas scale."""
    sh = _sheet()
    sp, meta = {}, {}

    def put(name, arr, kind='fix', cap=0):
        sp[name] = arr; meta[name] = dict(kind=kind, w=arr.shape[1], h=arr.shape[0], cap=cap)

    d = lambda v: v * S
    put('tile', _rs(_carve(_tight(_crop(sh, 16, 72, 244, 298))), d(TILE), d(TILE)))
    put('tile_sel', _rs(_carve(_tight(_crop(sh, 253, 69, 476, 302))), d(TILE), d(TILE)))
    cov = np.array(Image.open(os.path.join(ART, 'cover.png')).convert('RGBA'))
    put('cover', _rs(cov, d(TILE - 6), d(TILE - 6)))
    al = _tight(_crop(sh, 506, 104, 612, 278)); ar = _tight(_crop(sh, 686, 104, 794, 278))
    put('arrow_l', _rs(al, d(34) * al.shape[1] / al.shape[0], d(34))); put('arrow_r', _rs(ar, d(34) * ar.shape[1] / ar.shape[0], d(34)))
    cl = _tight(_crop(sh, 840, 92, 1040, 290)); cp = _tight(_crop(sh, 1050, 92, 1248, 290))
    put('close', _rs(cl, d(50), d(50))); put('close_p', _rs(cp, d(50), d(50)))
    bg = _tight(_crop(sh, 22, 378, 240, 472))
    hole = ndi.binary_fill_holes(bg[..., 3] > 40) & (bg[..., 3] <= 40)
    bg[hole] = (255, 255, 255, 235)       # the sheet's badge is an outline only: fill it white so dark numbers read on any cover
    put('badge', _rs(bg, d(44), d(22)))
    tr = _tight(_crop(sh, 311, 400, 758, 452))
    put('track', _rs(tr, d(10) * tr.shape[1] / tr.shape[0] * 0.2, d(10)), 'h3', cap=int(d(5)))
    sg = _tight(_crop(sh, 813, 400, 976, 452))
    put('seg', _rs(sg, d(10) * sg.shape[1] / sg.shape[0], d(10)))
    so, sn = _tight(_crop(sh, 24, 724, 292, 866)), _tight(_crop(sh, 332, 725, 596, 865))
    put('sw_off', _rs(so, d(88), d(88) * so.shape[0] / so.shape[1])); put('sw_on', _rs(sn, d(88), d(88) * so.shape[0] / so.shape[1]))
    put('knob', _rs(_tight(_crop(sh, 679, 722, 826, 869)), d(34), d(34)))
    bars = _bars(sh)
    pats = ([.45, .9, .65, .4], [.85, .5, .95, .6], [.55, .75, .4, .9], [.9, .6, .75, .45])
    ew, eh = 24.0, 22.0
    for i, pat in enumerate(pats):
        cv = np.zeros((int(round(d(eh))), int(round(d(ew))), 4), np.uint8)
        bw = d(ew) / (len(bars) * 1.5 - 0.5)
        for j, b in enumerate(bars):
            bh = max(2, int(round(d(eh) * pat[j])))
            x = int(round(j * bw * 1.5))
            r = _rs(b, bw, bh)
            cv[cv.shape[0] - bh:, x:x + r.shape[1]] = r[:, :cv.shape[1] - x]
        put('eq%d' % (i + 1), cv)
    put('disc', _rs(_tight(_crop(sh, 956, 966, 1192, 1202)), d(44), d(44)))
    fd = _tight(_crop(sh, 26, 986, 836, 1112), 2)
    put('fade', _rs(fd, 8, 128))
    return sp, meta


ORDER = ['tile', 'tile_sel', 'cover', 'arrow_l', 'arrow_r', 'close', 'close_p', 'badge', 'track', 'seg', 'sw_off', 'sw_on', 'knob',
         'eq1', 'eq2', 'eq3', 'eq4', 'disc', 'fade']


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


# ---------------------------------------------------------------- layout (design units, strip top-left = 0,0); shared with radio_ui.c through sprites.h
def layout(meta):
    d = lambda n, k='w': meta[n][k] / S
    Lo = {}
    Lo['TILE'] = TILE; Lo['TILE_STEP'] = TILE + 14.0; Lo['TILE_X'] = 258.0; Lo['TILE_Y'] = 22.0; Lo['COVER_IN'] = 3.0
    Lo['CX'] = Lo['TILE_X'] + (5 * Lo['TILE_STEP'] - 14.0) / 2
    Lo['AL_X'] = Lo['TILE_X'] - 12.0 - d('arrow_l'); Lo['AR_X'] = Lo['TILE_X'] + 5 * Lo['TILE_STEP'] - 14.0 + 12.0
    Lo['ARR_Y'] = Lo['TILE_Y'] + (TILE - d('arrow_l', 'h')) / 2
    Lo['LABEL_Y'] = 40.0
    Lo['SW_X'] = 22.0; Lo['SW_Y'] = 62.0; Lo['SW_W'] = d('sw_off'); Lo['SW_H'] = d('sw_off', 'h')
    Lo['KNOB_Y'] = Lo['SW_Y'] + (Lo['SW_H'] - d('knob')) / 2; Lo['KNOB_ON_X'] = Lo['SW_X'] + Lo['SW_W'] - 4.0 - d('knob'); Lo['KNOB_OFF_X'] = Lo['SW_X'] + 4.0
    Lo['DISC_W'] = d('disc'); Lo['DISC_X'] = 150.0; Lo['DISC_Y'] = Lo['SW_Y'] + (Lo['SW_H'] - Lo['DISC_W']) / 2
    Lo['CLOSE_W'] = d('close'); Lo['CLOSE_X'] = 850.0; Lo['CLOSE_Y'] = 56.0
    Lo['BAR_W'] = 300.0; Lo['BAR_X'] = Lo['CX'] - 150.0; Lo['BAR_Y'] = 134.0
    Lo['TITLE_Y'] = 172.0; Lo['SUB_Y'] = 206.0
    Lo['BADGE_X'] = 7.0; Lo['BADGE_Y'] = TILE - 7.0 - d('badge', 'h')
    return Lo


def write_header(path=None):
    sp, meta = build()
    Lo = layout(meta)
    names = ['SP_' + n.upper() for n in ORDER]
    out = ['/* Generated by tools/radio_ui/make_sprites.py. Do not edit. */', '#define SPR_S %sf' % S, 'enum { %s, SP_COUNT };' % ', '.join(names)]
    for key in ('w', 'h'):
        out.append('static const short SPR_%s[SP_COUNT] = { %s };' % (key.upper(), ', '.join(str(meta[n][key]) for n in ORDER)))
    out.append('static const short SPR_CAP[SP_COUNT] = { %s };' % ', '.join(str(meta[n].get('cap', 0)) for n in ORDER))
    out.append('#define STRIP_W %.1ff\n#define STRIP_H %.1ff\n#define STRIP_TOP %.1ff' % (PW, PH, PTOP))
    for k, v in Lo.items(): out.append('#define %s %.2ff' % (k, v))
    open(path or os.path.join(HERE, 'sprites.h'), 'w').write('\n'.join(out) + '\n')
    return sp, meta, Lo


if __name__ == '__main__':
    sp, meta, Lo = write_header()
    pos = pack(sp)
    print('%d sprites, %d px of atlas; sizes %s' % (len(sp), sum(a.shape[0] * a.shape[1] for a in sp.values()), {n: (m['w'], m['h']) for n, m in meta.items()}))

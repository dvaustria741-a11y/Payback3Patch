#!/usr/bin/env python3
"""Patch libpayback3.so (arm64) inside split_config.arm64_v8a.apk: in-game radio panel (v3.0.5, runs after patch_menu.py and patch_hud_images.py).
usage: patch_radio_ui.py base.apk split_config.arm64_v8a.apk   (P3_RADIO_UI=0 disables)

v2: the panel is drawn from sprites. This script also packs the sprites (tools/radio_ui/make_sprites.py, art in assets/radio_v2/) into the empty
UI atlas area below the HUD images, in base.apk (Data/Additional/FE.amct), and appends the sprite rect table to the blob.

Same approach as the AdarshMPro mod: tap the game's own radio button in the vehicle HUD and the panel opens.
  * Appends tools/radio_ui/radio_ui.c (committed build: assets/radio_ui.bin) to the menu cave (phdr #8, R+X PT_LOAD at CAVE).
  * 0x215230  `bl 0x20dbc4` (vehicle HUD draw, x0 = vehicle) -> radio_ui_hook: runs the original, then draws the panel with the
              game's own filled-rect / text functions (no atlas sprites).
  * 0x20cd88  `bl 0x1c4df0` (radio button tap: next station) -> radio_ui_tap: toggles the panel, station unchanged. The panel has
              its own STATION button that calls 0x1c4df0.
  * 0x329ea4  `bl 0x327dcc` (frame loop) -> radio_ui_tick: frame counter, closes the panel after leaving the vehicle.
  * Panel state lives in the zero page patch_menu.py added after .bss (BSS_OLD_END + 0x500). Song pick route is the same as
    patch_radio.py (station track = chosen song, elapsed = 0, stop stream). P3_RADIO_SWAPV=1 swaps the sprite colour byte order, P3_RADIO_SWAPT=0 turns the text colour swap off (on by default).
Env: P3_RADIO_UI (default 1, 0 = off).
"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__))); from p3ver import A, F, G as _P3G  # v3.0.6: A() maps 3.0.5 addresses, F() picks the _306 blob
import hashlib, json, os, shutil, struct, subprocess, sys, tempfile, zipfile
try:
    import numpy, PIL, scipy
except ImportError:
    import importlib
    _l = os.path.join(tempfile.gettempdir(), 'p3_pylibs')
    subprocess.check_call([sys.executable, '-m', 'pip', 'install', '-q', '--target', _l, 'numpy', 'pillow', 'scipy'])
    sys.path.insert(0, _l); importlib.invalidate_caches()
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'tools', 'atlas'), os.path.join(HERE, '..', 'tools', 'radio_ui')]
import patch_menu as M
from patch_menu import bl_, w, put
import amct, rgba4444 as R4, make_sprites, patch_glyphs as G

LIB = M.LIB
PHDR_NOTE = M.PHDR_NOTE
PHDR_LOAD3 = 0x40 + 3 * 0x38
CAVE, BSS_OLD_END = 0x5380000, A(0x537de58)
SITE_HUD, FN_HUD = A(0x215230), A(0x20dbc4)
SITE_TAP, FN_TAP = A(0x20cd88), A(0x1c4df0)
SITE_TICK, FN_TICK = A(0x329ea4), A(0x327dcc)
ST_OFF, ST_SIZE = 0x500, 0x40                 # inside patch_menu's zero page (patch_radio uses +0x400..+0x410)
CAVE_LIMIT = 0x3000 + 0x2000 + 0x4000


def load_blob():
    meta = json.load(open(os.path.join(HERE, '..', 'assets', F('radio_ui.json'))))
    blob = open(os.path.join(HERE, '..', 'assets', F('radio_ui.bin')), 'rb').read()
    assert hashlib.sha1(blob).hexdigest() == meta['sha1'] and len(blob) == meta['size'], 'radio_ui.bin does not match radio_ui.json'
    return bytearray(blob), meta


GUARDS = {A(0x24f004): 0xFC190FEE, A(0x252138): 0xF0001C48, A(0x22f308): 0x6DB63BEF, A(0x22eb58): 0xFC1A0FE8, A(0x1bc7b4): 0xA9BE7BFD, A(0x1caa50): 0xA9BD7BFD,
          FN_TAP: 0x528000A8, FN_HUD: 0x6DB63BEF, FN_TICK: 0x6DB733ED}
GUARDS = _P3G('radio_ui', GUARDS)
SITES = ((SITE_HUD, FN_HUD), (SITE_TAP, FN_TAP), (SITE_TICK, FN_TICK))


def patch_so(data, atlas):
    """-> (new lib bytes, applied?)"""
    d = bytearray(data)
    if not (len(d) > 0x400000 and all(w(d, a) == v for a, v in GUARDS.items()) and all(w(d, s) == bl_(s, f) for s, f in SITES)):
        print('patch_radio_ui: lib is not v3.0.5, skipped'); return bytes(d), False
    nt = struct.unpack_from('<IIQQQQQQ', d, PHDR_NOTE)
    if nt[0] == 4:
        print('patch_radio_ui: patch_menu cave not present (P3_RUNTIME=0), skipped'); return bytes(d), False
    assert nt[0] == 1 and nt[1] == 5 and nt[3] == CAVE, 'phdr #8 is not the patch_menu cave'
    off, filesz = nt[2], nt[5]
    assert nt[6] == filesz and off + filesz == len(d), 'menu cave is not the last thing in the lib file'
    l3 = struct.unpack_from('<IIQQQQQQ', d, PHDR_LOAD3)
    assert l3[3] + l3[6] == BSS_OLD_END + M.MEMSZ_ADD, 'unexpected .bss end (patch_menu not applied?)'
    assert ST_OFF + ST_SIZE <= M.MEMSZ_ADD
    blob, meta = load_blob()
    base = CAVE + filesz
    blob += atlas['table']                       # sprite rects (u16 x, y, w, h each) right after the code
    blob += b'\0' * (-len(blob) % 16)             # keep the cave end 16-byte aligned (19 rects = 152 bytes) for the patches that append after this one
    assert base % 16 == 0 and filesz + len(blob) <= CAVE_LIMIT, 'cave too large'
    struct.pack_into('<I', blob, meta['cfg_vaddr'], base)
    struct.pack_into('<I', blob, meta['cfg_table'], base + meta['size'])
    for k in ('rx', 'ry', 'rw', 'rh'):
        struct.pack_into('<I', blob, meta['cfg_' + k], atlas[k])
    struct.pack_into('<I', blob, meta['cfg_swapv'], 1 if os.environ.get('P3_RADIO_SWAPV') == '1' else 0)
    struct.pack_into('<I', blob, meta['cfg_swapt'], 0 if os.environ.get('P3_RADIO_SWAPT') == '0' else 1)   # default 1: measured in game (orange showed blue without the swap)
    d += blob
    struct.pack_into('<QQ', d, PHDR_NOTE + 32, filesz + len(blob), filesz + len(blob))
    put(d, SITE_HUD, bl_(SITE_HUD, base))
    put(d, SITE_TAP, bl_(SITE_TAP, base + meta['tap_off']))
    put(d, SITE_TICK, bl_(SITE_TICK, base + meta['tick_off']))
    return bytes(d), True


def rezip(apk, name, data):
    t = tempfile.mkdtemp(); p = os.path.join(t, name)
    os.makedirs(os.path.dirname(p)); open(p, 'wb').write(data)
    subprocess.run(['zip', '-q', '-X', '-0', os.path.abspath(apk), name], cwd=t, check=True); shutil.rmtree(t)


def build_atlas(base):
    """Sprites -> new FE.amct bytes, the sprite rect table and the pause glyph's atlas rect. Nothing is written yet."""
    with zipfile.ZipFile(base) as z:
        blob = z.read(G.ATLAS); dat = z.read(G.DAT)
    hd, raw = amct.decode(blob)
    assert (hd['fmt'], hd['w'], hd['h']) == (3, 2048, 2048), 'unexpected FE.amct layout'
    words = R4.atlas_view(raw)
    fx, fy, fw, fh = make_sprites.FREE
    assert not words[fy:fy + fh, fx:fx + fw].any(), 'atlas area for the radio sprites is not empty (HUD images grew into it?)'
    sp, meta = make_sprites.build()
    pos = make_sprites.pack(sp)
    table = b''
    for n in make_sprites.ORDER:
        x, y = pos[n]; h, w = sp[n].shape[:2]
        words[y:y + h, x:x + w] = R4.pack(sp[n])             # true colour RGBA4444, see tools/atlas/rgba4444.py
        table += struct.pack('<HHHH', x, y, w, h)
    new = amct.encode(hd, R4.to_bytes(words)); amct.verify(new, R4.to_bytes(words))
    ent, _ = G.entries(dat); s, _e = ent[0x1a2]
    rw, rh, _o, rx, ry = struct.unpack_from('<HHbHH', dat, s)
    return new, dict(table=table, rx=rx, ry=ry, rw=rw, rh=rh)


def main(base, split):
    if os.environ.get('P3_RADIO_UI', '1') == '0':
        print('radio ui patch disabled'); return
    new_atlas, atlas = build_atlas(base)
    with zipfile.ZipFile(split) as z:
        data = z.read(LIB)
    new, applied = patch_so(data, atlas)
    if not applied:
        return
    rezip(split, LIB, new); rezip(base, G.ATLAS, new_atlas)
    print('patched', LIB, 'radio panel (vehicle HUD hook, %d sprites in the UI atlas)' % len(make_sprites.ORDER))


if __name__ == '__main__':
    main(*sys.argv[1:3])

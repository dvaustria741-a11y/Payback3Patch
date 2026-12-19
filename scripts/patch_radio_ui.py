#!/usr/bin/env python3
"""Patch libpayback3.so (arm64) inside split_config.arm64_v8a.apk: in-game radio panel (step 2 of the radio feature).

What it does (v3.0.4 only, runs after patch_menu.py; independent of patch_radio.py):
  * Appends tools/radio_ui/radio_ui.c (committed build: assets/radio_ui.bin) to the menu cave (phdr #8, R+X PT_LOAD at CAVE).
  * Replaces the `bl 0x325d54` (gameplay render; its result is the loop-continue flag) at 0x327e2c in the per-frame game loop
    0x327ad0 with a call to the blob. Unless the pause screen is up (byte 0x2f52745; 0x1f6d00 is the pause screen draw), the
    blob reads taps (consumed when they hit the panel), draws the open button / panel with the sprites patch_radio_atlas.py
    put in the UI atlas, then runs the original 0x325d54 and returns its result.
  * The panel state lives in the zero page patch_menu.py added after .bss (BSS_OLD_END + 0x500, 20 bytes).
  * The panel picks a song with the same route as patch_radio.py (current station's track = chosen song, elapsed = 0,
    stop stream). Colour byte order switches: P3_RADIO_SWAPV=1 / P3_RADIO_SWAPT=1 (vertex colours / text colours).
Env: P3_RADIO_UI (default 1, 0 = off). Static analysis only: not tested in game.
"""
import hashlib, json, os, struct, subprocess, sys, zipfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'tools', 'radio_ui'))
import patch_menu as M
from patch_menu import bl_, w, put

LIB = M.LIB
PHDR_NOTE = M.PHDR_NOTE
PHDR_LOAD3 = 0x40 + 3 * 0x38
CAVE, BSS_OLD_END = 0x5380000, 0x537bed8
GAME_SITE, GAME_FN = 0x327e2c, 0x325d54
ST_OFF, ST_SIZE = 0x500, 0x20                 # radio_ui state inside patch_menu's zero page (patch_radio uses +0x400..+0x410)
CAVE_LIMIT = 0x3000 + 0x2000 + 0x4000


def _deps():
    try:
        import numpy, PIL, scipy
    except ImportError:
        import importlib, tempfile
        d = os.path.join(tempfile.gettempdir(), 'p3_pylibs')
        subprocess.check_call([sys.executable, '-m', 'pip', 'install', '-q', '--target', d, 'numpy', 'pillow', 'scipy'])
        sys.path.insert(0, d); importlib.invalidate_caches()


def load_blob():
    meta = json.load(open(os.path.join(HERE, '..', 'assets', 'radio_ui.json')))
    blob = open(os.path.join(HERE, '..', 'assets', 'radio_ui.bin'), 'rb').read()
    assert hashlib.sha1(blob).hexdigest() == meta['sha1'] and len(blob) == meta['size'], 'radio_ui.bin does not match radio_ui.json'
    _deps()
    import gen_sprites_h
    assert hashlib.sha1(gen_sprites_h.text().encode()).hexdigest() == meta['sprites_h'], \
        'sprite layout changed: rebuild assets/radio_ui.bin with tools/radio_ui/build.py'
    return bytearray(blob), meta


GUARDS = {0x325d54: 0x6DB733ED, 0x24ce30: 0x6DBC2BEB, 0x22d6bc: 0x6DB63BEF, 0x22cf0c: 0xFC1A0FE8, 0x1baf44: 0xA9BE7BFD,
          0x1c35a4: 0xA9BE7BFD, 0x327e2c: 0x97FFF7CA}


def patch_so(data):
    d = bytearray(data)
    if not (len(d) > 0x400000 and all(w(d, a) == v for a, v in GUARDS.items()) and w(d, GAME_SITE) == bl_(GAME_SITE, GAME_FN)):
        print('patch_radio_ui: lib is not v3.0.4, skipped'); return bytes(d)
    nt = struct.unpack_from('<IIQQQQQQ', d, PHDR_NOTE)
    if nt[0] == 4:
        print('patch_radio_ui: patch_menu cave not present (P3_RUNTIME=0), skipped'); return bytes(d)
    assert nt[0] == 1 and nt[1] == 5 and nt[3] == CAVE, 'phdr #8 is not the patch_menu cave'
    off, filesz = nt[2], nt[5]
    assert nt[6] == filesz and off + filesz == len(d), 'menu cave is not the last thing in the lib file'
    l3 = struct.unpack_from('<IIQQQQQQ', d, PHDR_LOAD3)
    assert l3[3] + l3[6] == BSS_OLD_END + M.MEMSZ_ADD, 'unexpected .bss end (patch_menu not applied?)'
    assert ST_OFF + ST_SIZE <= M.MEMSZ_ADD
    blob, meta = load_blob()
    base = CAVE + filesz
    assert base % 16 == 0 and filesz + len(blob) <= CAVE_LIMIT, 'cave too large'
    struct.pack_into('<I', blob, meta['cfg_vaddr'], base)
    struct.pack_into('<I', blob, meta['cfg_swapv'], 1 if os.environ.get('P3_RADIO_SWAPV') == '1' else 0)
    struct.pack_into('<I', blob, meta['cfg_swapt'], 1 if os.environ.get('P3_RADIO_SWAPT') == '1' else 0)
    d += blob
    struct.pack_into('<QQ', d, PHDR_NOTE + 32, filesz + len(blob), filesz + len(blob))
    put(d, GAME_SITE, bl_(GAME_SITE, base))
    return bytes(d)


def patch_apk(apk):
    out = apk + '.new'
    with zipfile.ZipFile(apk) as zi, zipfile.ZipFile(out, 'w') as zo:
        for info in zi.infolist():
            data = zi.read(info.filename)
            if info.filename == LIB:
                new = patch_so(data)
                if new != data: print('patched', LIB, 'radio panel (hook at 0x327e2c)')
                data = new
            zo.writestr(info, data, compress_type=info.compress_type)
    os.replace(out, apk)


if __name__ == '__main__':
    if os.environ.get('P3_RADIO_UI', '1') == '0':
        print('radio ui patch disabled'); sys.exit(0)
    patch_apk(sys.argv[1])

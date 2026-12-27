#!/usr/bin/env python3
"""Patch libpayback3.so (arm64) inside split_config.arm64_v8a.apk: Camera button in the vehicle HUD (v3.0.4 only, runs after patch_menu.py and patch_radio_ui.py).

  * Appends assets/camera_btn.bin (source: tools/camera_btn/camera_btn.S) to the menu cave (phdr #8).
  * 0x20ce00  `fmadd s10, s9, s14, s10` (right after the Radio button glyph 0x1be is drawn in the big vehicle HUD button function,
              0x20ba30..0x20dbc4) -> `bl camera_btn_hook`. The hook runs with that function's live registers: it advances to the next
              button slot, runs the same tap test (0x205728) and click sound (0x1caa50) as the Radio button, draws the stock camera
              glyph 0x1a4 (FE.dat) centred like the other buttons (0x24f6b4 / 0x24f6d8 / 0x24f004), then advances the slot again.
              Buttons after Radio move one slot over. The button only shows where the Radio button shows.
  * Tap: IN VEHICLE camera setting (u32 at vaddr 0x4273fd0, the row value of Options > Camera > IN VEHICLE; 0 Third person,
         1 First person, 2 Hood) cycles Third person -> First person -> Hood -> Third person (0 -> 1 -> 2 -> 0). ON FOOT (0x4273fd4) is not touched. The game reads the setting in 0x26bd6c.
  * ON FOOT: 0x201210 (pause button glyph draw in the on-foot HUD) -> `bl foot_hook`: draws the pause glyph, then a camera button 4.75 button
    widths to the right of it (right of the minimap), tap = ON FOOT camera (u32 at 0x4273fd4) Third person <-> First person. The tap flag
    is the global behind GOT 0x5cc870 (same one the vehicle buttons use). It is only shown on foot: the game's own camera selector 0x26bd6c
    (runs every frame) is hooked at its three value loads (0x26bd94 / 0x26be14 / 0x26be2c) to keep an in-vehicle flag byte at 0x537e3d8
    (patch_menu zero page + 0x580); the vehicle HUD function itself also runs on foot, so it cannot be used for that.
  * ON FOOT Scope button (glyph 0x2a2): toggles a real aim (0x2d8264 -> aim_hook, 0x2cbaa0 -> fire_hook). Bright = on. Cleared in a vehicle.
Env: P3_CAMERA_BTN (default 1, 0 = off).
"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__))); from p3ver import A, F, G  # v3.0.6: A() maps 3.0.5 addresses, F() picks the _306 blob
import hashlib, json, os, struct, sys, zipfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import patch_menu as M
from patch_menu import bl_, w, put

LIB = M.LIB
PHDR_NOTE = M.PHDR_NOTE
CAVE = 0x5380000
SITE = A(0x20ce00)
SEL_FOOT = A(0x26bd94)        # in 0x26bd6c (the game's camera mode selector, runs every frame): `ldr w8,[x8,#0x114]` (ON FOOT value) -> bl sel_foot (clears the in-vehicle flag)
SEL_PICK = A(0x26be14)        # `ldr w8,[x8]` (vehicle-or-foot pick) -> bl sel_pick (sets the flag from the address picked)
SEL_VEH = A(0x26be2c)         # `ldr w8,[x8,#0x110]` (IN VEHICLE value) -> bl sel_veh (sets the in-vehicle flag)
SITE_FOOT2 = A(0x2011e4)       # `bl 0x24b4a4` that draws the pause glyph 0x1a2 on the normal gameplay path -> bl foot_hook2
SITE_AIM = A(0x2d8264)          # `ldrb w8,[sp,#104]` (fire byte) in the player update -> bl aim_hook (Scope = Shoot held)
SITE_FIRE = A(0x2cbaa0)         # `strb w8,[x19,#1500]` in the weapon update -> bl fire_hook (drops the shot while Scope injects)
SITE_CLR_HUD = A(0x281378)      # `strb wzr,[x8,x25]` HUD Shoot widget, released -> bl clr_hud (keeps Scope's mark)
SITE_CLR_PED = A(0x2d6da0)      # `strb wzr,[x11,x8]` player update clears the entry -> bl clr_ped
SITE_CLR_HUD2 = A(0x282034)     # `strb wzr,[x9,w25,sxtw]` -> bl clr_hud2
SITE_FOOT = A(0x201210)        # `bl 0x24f004` that draws the pause glyph 0x1a2 in the on-foot HUD: -> bl foot_hook
CAVE_LIMIT = 0x3000 + 0x2000 + 0x4000
GUARDS = {SITE_CLR_HUD: 0x3839691F, SITE_CLR_PED: 0x3828697F, SITE_CLR_HUD2: 0x3839C93F, SITE_AIM: 0x3941A3E8, A(0x2d8268): 0x34000408, SITE_FIRE: 0x39177268, SITE: 0x1F0E292A, SEL_FOOT: 0xB9411508, SEL_PICK: 0xB9400108, SEL_VEH: 0xB9411108, SITE_FOOT: 0x9401377D, SITE_FOOT2: 0x940128B0, A(0x24f004): 0xFC190FEE, A(0x24f6b4): 0x2F00E400, A(0x24f6d8): 0x2F00E400, A(0x205728): 0xF0001E28,
          A(0x1caa50): 0xA9BD7BFD, A(0x26bd94): 0xB9411508, A(0x26be2c): 0xB9411108}
GUARDS = G('camera_btn', GUARDS)


def load_blob():
    meta = json.load(open(os.path.join(HERE, '..', 'assets', F('camera_btn.json'))))
    blob = open(os.path.join(HERE, '..', 'assets', F('camera_btn.bin')), 'rb').read()
    assert hashlib.sha1(blob).hexdigest() == meta['sha1'] and len(blob) == meta['size'], 'camera_btn.bin does not match camera_btn.json'
    return bytearray(blob), meta


def patch_so(data):
    d = bytearray(data)
    if not (len(d) > 0x400000 and all(w(d, a) == v for a, v in GUARDS.items())):
        print('patch_camera_btn: lib is not v3.0.4, skipped'); return bytes(d)
    nt = struct.unpack_from('<IIQQQQQQ', d, PHDR_NOTE)
    if nt[0] == 4:
        print('patch_camera_btn: patch_menu cave not present (P3_RUNTIME=0), skipped'); return bytes(d)
    assert nt[0] == 1 and nt[1] == 5 and nt[3] == CAVE, 'phdr #8 is not the patch_menu cave'
    off, filesz = nt[2], nt[5]
    assert nt[6] == filesz and off + filesz == len(d), 'menu cave is not the last thing in the lib file'
    blob, meta = load_blob()
    base = CAVE + filesz
    assert base % 16 == 0 and filesz + len(blob) <= CAVE_LIMIT, 'cave too large'
    struct.pack_into('<I', blob, meta['cfg_vaddr'], base + meta['cfg_vaddr'])
    d += blob
    struct.pack_into('<QQ', d, PHDR_NOTE + 32, filesz + len(blob), filesz + len(blob))
    put(d, SITE, bl_(SITE, base))
    # 0x26bd6c is a leaf function that returns through x30, so these three are plain jumps (a bl would clobber x30 and the function would return into itself); each stub ends in a jump back to site + 4
    for site, name in ((SEL_FOOT, 'sel_foot'), (SEL_PICK, 'sel_pick'), (SEL_VEH, 'sel_veh')):
        put(d, site, M.b_(site, base + meta[name]))
        put(d, len(d) - len(blob) + meta[name + '_tail'], M.b_(base + meta[name + '_tail'], site + 4))
    put(d, SITE_FOOT, bl_(SITE_FOOT, base + meta['foot_hook']))
    put(d, SITE_FOOT2, bl_(SITE_FOOT2, base + meta['foot_hook2']))
    put(d, SITE_AIM, bl_(SITE_AIM, base + meta['aim_hook']))
    put(d, SITE_FIRE, bl_(SITE_FIRE, base + meta['fire_hook']))
    put(d, SITE_CLR_HUD, bl_(SITE_CLR_HUD, base + meta['clr_hud']))
    put(d, SITE_CLR_PED, bl_(SITE_CLR_PED, base + meta['clr_ped']))
    put(d, SITE_CLR_HUD2, bl_(SITE_CLR_HUD2, base + meta['clr_hud2']))
    return bytes(d)


def patch_apk(apk):
    out = apk + '.new'
    with zipfile.ZipFile(apk) as zi, zipfile.ZipFile(out, 'w') as zo:
        for info in zi.infolist():
            data = zi.read(info.filename)
            if info.filename == LIB:
                new = patch_so(data)
                if new != data: print('patched', LIB, 'camera button (vehicle HUD hook)')
                data = new
            zo.writestr(info, data, compress_type=info.compress_type)
    os.replace(out, apk)


if __name__ == '__main__':
    if os.environ.get('P3_CAMERA_BTN', '1') == '0':
        print('camera button patch disabled'); sys.exit(0)
    patch_apk(sys.argv[1])

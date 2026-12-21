#!/usr/bin/env python3
"""Patch libpayback3.so (arm64, v3.0.4): knife hold pose stays on (held-weapon state 0).

Read from the real lib (anim builder 0x124a90) and from a P3Probe.bin taken with the knife held (state 0, ammo 20; the pistol is state 13):
  The held-weapon state [char+0x604] = 0 (cbz at 0x125fec -> 0x1261c0) is the knife. It uses ONE arm-layer clip (50) and, being a single clip,
  its layer weight is the smoothed aim ramp s12 (from [char+0x5de], 0 idle / 40 while Shoot is held): 0x12642c `str s12,[sp,#0x1b0]`.
  So at idle there was no arm layer at all = the knife was just stuck in the hand with the plain run/idle arms (the "statue").
Now: 0x12642c jumps to a hook in the menu cave: when [char+0x604] == 0 it stores 1.0 as the layer weight instead of s12, otherwise the stock store.
s12 itself is left untouched (it is read again at 0x126638 for the aim logic). The clip (hold pose -> slash -> hold pose) is clip 50, written by
scripts/patch_anim.py from assets/knife.bin; its last frame is what shows while the knife is only held (attack timer stays 0 after a throw).

Runs after patch_menu.py: the code is appended to the menu cave segment (phdr #8) like patch_radio.py. Every site word is checked first;
any other build, or no cave (P3_RUNTIME=0), leaves the lib untouched. P3_KNIFE=0 disables.
"""
import os, struct, sys, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import patch_menu as M
from patch_menu import Asm, ldr_w, str_w, b_, w, put

LIB = M.LIB
PHDR_NOTE = M.PHDR_NOTE
CAVE = 0x5380000
SITE = 0x12642C                   # str s12, [sp, #0x1b0]   (single-clip layer: channel weight = ramp)
BACK = 0x126430                   # b 0x1264a4              (next instruction of the stock code)
SITE_WORD, BACK_WORD = 0xBD01B3EC, 0x1400001D
CHECKS = {0x125FEC: 0x34000EA8,   # cbz w8, 0x1261c0        (state 0 -> knife block)
          0x1261D8: 0x52800648,   # mov w8, #0x32           (the knife block's clip)
          0x126428: 0x54000061,   # b.ne 0x126434           (pair path; w21 == 0x3b means single clip)
          SITE: SITE_WORD, BACK: BACK_WORD}
STATE = 0x604
MOVZ_W16_1_0 = 0x52A00000 | (0x3F80 << 5) | 16     # movz w16, #0x3f80, lsl #16  (= 1.0f)


def build(base):
    a = Asm(base)
    a.label('h_knife')
    a.w(ldr_w(16, 19, STATE))                       # w16 = held-weapon state (x19 = character anim object here)
    a.cbnz_w(16, 'hk_stock')
    a.w(MOVZ_W16_1_0); a.w(str_w(16, 31, 0x1B0))    # knife: layer weight 1.0
    a.b(BACK)
    a.label('hk_stock')
    a.w(SITE_WORD)                                  # str s12, [sp, #0x1b0]   (stock instruction)
    a.b(BACK)
    return a.finish(), a.labels


def patch_so(data):
    d = bytearray(data)
    if not all(len(d) > x + 4 and w(d, x) == v for x, v in CHECKS.items()):
        print('patch_knife: sites do not match (other game build?), lib left untouched'); return bytes(d)
    nt = struct.unpack_from('<IIQQQQQQ', d, PHDR_NOTE)
    if nt[0] == 4:
        print('patch_knife: patch_menu cave not present (P3_RUNTIME=0), skipped'); return bytes(d)
    assert nt[0] == 1 and nt[1] == 5 and nt[3] == CAVE, 'phdr #8 is not the patch_menu cave'
    off, filesz = nt[2], nt[5]
    assert nt[6] == filesz and off + filesz == len(d), 'menu cave is not the last thing in the lib file'
    base = CAVE + filesz
    assert base % 16 == 0
    words, L = build(base)
    code = struct.pack('<%dI' % len(words), *words)
    assert filesz + len(code) <= 0x3000 + 0x2000, 'cave too large'
    d += code
    struct.pack_into('<QQ', d, PHDR_NOTE + 32, filesz + len(code), filesz + len(code))   # p_filesz, p_memsz
    put(d, SITE, b_(SITE, L['h_knife']))
    print('patch_knife: knife arm layer (held-weapon state 0, clip 50) kept at weight 1.0')
    return bytes(d)


def patch_apk(apk):
    out = apk + '.new'
    done = False
    with zipfile.ZipFile(apk) as zi, zipfile.ZipFile(out, 'w') as zo:
        for info in zi.infolist():
            data = zi.read(info.filename)
            if info.filename == LIB:
                data = patch_so(data); done = True
            zo.writestr(info, data, compress_type=info.compress_type)
    assert done, LIB + ' not found in ' + apk
    os.replace(out, apk)


if __name__ == '__main__':
    if os.environ.get('P3_KNIFE', '1') == '0':
        print('patch_knife: disabled'); sys.exit(0)
    patch_apk(sys.argv[1])

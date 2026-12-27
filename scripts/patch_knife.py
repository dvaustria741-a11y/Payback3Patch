#!/usr/bin/env python3
"""Patch libpayback3.so (arm64, v3.0.4): knife (held-weapon state [char+0x604] == 0) animation.

Read from the real lib (anim builder 0x1251bc). The knife uses one arm-layer clip (50); its phase is clamp(1 + timer/100, 0, 1) with the
attack timer [char+0x678] counting up from negative to 0.
  * Hold: the arm layer is OFF unless an attack is running, so the arms are the stock ones (like with the pistol).
  * Attack: layer weight fades in/out over 12 timer units; clip 50 holds 4 attacks of 30 frames (tools/anim/make_attacks.py).
    Each new attack (timer jumped back down) plays the next one. Per-character state (u16 last timer, u16 attack count) is kept in
    64 words at .bss + 0x600 (zero page added by patch_menu.py; radio uses +0x400..0x540, camera button +0x580).

Runs after patch_menu.py: the code is appended to the menu cave segment (phdr #8). Every site word is checked first;
any other build, or no cave (P3_RUNTIME=0), leaves the lib untouched. P3_KNIFE=0 disables.
"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__))); from p3ver import A, F  # v3.0.6: A() maps 3.0.5 addresses, F() picks the _306 blob
import os, struct, sys, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import patch_menu as M
from patch_menu import Asm, ldr_w, b_, w, put

LIB = M.LIB
PHDR_NOTE = M.PHDR_NOTE
CAVE = 0x5380000
TABLE = A(0x537de58) + 0x600          # patch_menu BSS_OLD_END (v3.0.4) + 0x600
PSITE, PSITE_WORD = A(0x12690c), 0x1400001A   # b 0x126974   (knife block, s0 = raw phase)
PBACK = A(0x126980)                  # past the stock clamp
SITE = A(0x126b58)                   # str s12, [sp, #0x1b0]   (single-clip layer: channel weight = ramp)
BACK = A(0x126b5c)                   # b 0x126bd0              (next instruction of the stock code)
SITE_WORD, BACK_WORD = 0xBD01B3EC, 0x1400001D
CHECKS = {A(0x126718): 0x34000EA8,   # cbz w8, 0x1268ec        (state 0 -> knife block)
          A(0x126904): 0x52800648,   # mov w8, #0x32           (the knife block's clip)
          A(0x126b54): 0x54000061,   # b.ne 0x126b60           (pair path; w21 == 0x3b means single clip)
          SITE: SITE_WORD, BACK: BACK_WORD,
          PSITE: PSITE_WORD}
STATE = 0x604
PHASE_HEAD = [
    0xA9BF2BE9,  # stp x9, x10, [sp, #-16]!
    0x1E217800,  # fminnm s0, s0, s1
    0x2F00E402,  # movi d2, #0
    0x1E226800,  # fmaxnm s0, s0, s2
    0x79CCF270,  # ldrsh w16, [x19, #0x678]
    0xCA531A6A,  # eor x10, x19, x19, lsr #6
    0xD344254A,  # ubfx x10, x10, #4, #6
]
PHASE_TAIL = [
    0x8B0A0929,  # add x9, x9, x10, lsl #2
    0x79C00131,  # ldrsh w17, [x9]
    0x7940052A,  # ldrh w10, [x9, #2]
    0x6B11021F,  # cmp w16, w17
    0x5400004A,  # b.ge #8
    0x1100054A,  # add w10, w10, #1
    0x79000130,  # strh w16, [x9]
    0x7900052A,  # strh w10, [x9, #2]
    0x1200054A,  # and w10, w10, #3
    0x52800391,  # mov w17, #28
    0x1E230222,  # ucvtf s2, w17
    0x1E220800,  # fmul s0, s0, s2
    0x528003D1,  # mov w17, #30
    0x1B117D4A,  # mul w10, w10, w17
    0x1E230142,  # ucvtf s2, w10
    0x1E222800,  # fadd s0, s0, s2
    0x52800F11,  # mov w17, #120
    0x1E230222,  # ucvtf s2, w17
    0x1E221800,  # fdiv s0, s0, s2
    0xA8C12BE9,  # ldp x9, x10, [sp], #16
]
WEIGHT = [
    0x79CCF270,  # ldrsh w16, [x19, #0x678]
    0x4B1003F1,  # neg w17, w16
    0x11019210,  # add w16, w16, #100
    0x6B11021F,  # cmp w16, w17
    0x1A91B210,  # csel w16, w16, w17, lt
    0x1E220200,  # scvtf s0, w16
    0x1E251001,  # fmov s1, #12.0
    0x1E211800,  # fdiv s0, s0, s1
    0x1E2E1001,  # fmov s1, #1.0
    0x1E217800,  # fminnm s0, s0, s1
    0x2F00E401,  # movi d1, #0
    0x1E216800,  # fmaxnm s0, s0, s1
    0xBD01B3E0,  # str s0, [sp, #0x1b0]
]


def build(base):
    a = Asm(base)
    a.label('h_weight')
    a.w(ldr_w(16, 19, STATE))                       # x19 = character object
    a.cbnz_w(16, 'hw_stock')
    for x in WEIGHT: a.w(x)                         # knife: weight from the attack timer only
    a.b(BACK)
    a.label('hw_stock')
    a.w(SITE_WORD)                                  # stock str s12, [sp, #0x1b0]
    a.b(BACK)
    a.label('h_phase')
    for x in PHASE_HEAD: a.w(x)
    a.addr(9, TABLE)
    for x in PHASE_TAIL: a.w(x)
    a.b(PBACK)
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
    assert filesz + len(code) <= 0x3000 + 0x2000 + 0x4000, 'cave too large'   # same total as patch_hud_images / patch_minimap (0x9000); the radio panel v2 grew the cave
    d += code
    struct.pack_into('<QQ', d, PHDR_NOTE + 32, filesz + len(code), filesz + len(code))   # p_filesz, p_memsz
    put(d, SITE, b_(SITE, L['h_weight']))
    put(d, PSITE, b_(PSITE, L['h_phase']))
    print('patch_knife: knife: stock arms when idle, 4 rotating attacks')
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

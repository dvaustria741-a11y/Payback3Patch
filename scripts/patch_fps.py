#!/usr/bin/env python3
"""Patch libpayback3.so (arm64) inside split_config.arm64_v8a.apk: add a 120 FPS option to Target FPS.

The game builds its Target FPS list once at startup (fn 0x17a294): [60, 40 if display is a multiple of 40, 30].
The menu labels come from MENUDATA_InitFrameRates (0x329120): one unrolled block per entry that only knows 30/40/60
and asserts on any other value. We:
  1. rebuild the list in place as [120 if the display runs ~120 Hz, 60, 40 if supported, 30]. The support test
     reuses the game's own check (0x10caac) with 60: true only when the display refresh rate is an integer
     multiple >= 2x of 60 (i.e. ~120 Hz), so 120 is never offered on a panel that cannot show it.
  2. make every label block accept 120 and map it to a private phrase id (0x2000).
  3. hook the phrase lookup (0x2feb28) so id 0x2000 returns the literal "120" (no Phrases_*.dat rewrite).
Code caves: 5 zero words after a `ret` at 0x552b10 (hook) and 3 zero words at 0x5afe84 (`adr x0` + `ret` + the "120" string).
Sites verified for Payback 3 v3.0.3 (versionCode 20) and v3.0.4 (versionCode 22). Env: P3_FPS120 (default 1, 0 = off).
"""
import os, struct, sys, zipfile

LIB = 'lib/arm64-v8a/libpayback3.so'

# Per-version sites. 3.0.3 = versionCode 20, 3.0.4 = versionCode 22 (same code, shifted; found by masked-signature search).
CFGS = [
    dict(INIT_LO=0x17a2c0, CHECK_FN=0x10caac, LOOKUP=0x2feb28, CAVE_HOOK=0x552b10, CAVE_STR=0x5afe84,
         BLOCK_FIRST=0x329168, ARR_OFF=0x400, G_PAGE=0x2593000, G_LOW=0x788),
    dict(INIT_LO=0x17a858, CHECK_FN=0x10cdac, LOOKUP=0x2ffd64, CAVE_HOOK=0x5551a4, CAVE_STR=0x5b11c4,
         BLOCK_FIRST=0x32a3a4, ARR_OFF=0x40c, G_PAGE=0x2596000, G_LOW=0x888),
    # 3.0.6 (versionCode 25): 3.0.5 sites mapped with tools/port/vamap.py; .bss moved +0xe00 (G_LOW 0x888 -> 0x698 in the next page, read from the game's own adrp/add at init, not from the +0xe00 guess); every guard in use()/build_init/patch_blocks still has to pass
    dict(INIT_LO=0x17a91c, CHECK_FN=0x10ce2c, LOOKUP=0x2fff9c, CAVE_HOOK=0x556024, CAVE_STR=0x5b2044,
         BLOCK_FIRST=0x32a630, ARR_OFF=0x40c, G_PAGE=0x2597000, G_LOW=0x698),
]
LABEL_ID = 0x2000
NOP = 0xD503201F

BLOCK_STRIDE = 0x64
BLOCK_COUNT = 7
BLOCK_WORDS = 13


def w(d, a):
    return struct.unpack_from('<I', d, a)[0]


def put(d, a, v):
    struct.pack_into('<I', d, a, v & 0xFFFFFFFF)


def mov_w(rd, imm):
    return 0x52800000 | (imm << 5) | rd


def cmp_w(rn, imm):
    return 0x7100001F | (imm << 10) | (rn << 5)


def b_(src, dst):
    off = (dst - src) // 4
    assert -(1 << 25) <= off < (1 << 25)
    return 0x14000000 | (off & 0x3FFFFFF)


def bl_(src, dst):
    return 0x94000000 | (b_(src, dst) & 0x3FFFFFF)


def bcond(src, dst, cond):
    off = (dst - src) // 4
    assert -(1 << 18) <= off < (1 << 18)
    return 0x54000000 | ((off & 0x7FFFF) << 5) | cond


def adrp(src, rd, target_page):
    delta = (target_page >> 12) - (src >> 12)
    return 0x90000000 | ((delta & 3) << 29) | (((delta >> 2) & 0x7FFFF) << 5) | rd


STR_REG = lambda rt, rn, rm: 0xB8200800 | (rm << 16) | (0b010 << 13) | (1 << 12) | (rn << 5) | rt


def build_init(d):
    a = INIT_LO
    orig = [w(d, INIT_LO + 4 * i) for i in range(23)]
    assert orig[0] == 0x52800500, 'unexpected mov w0,#0x28 at init'       # mov w0,#0x28
    assert orig[2] == 0xF81F83A8, 'unexpected stur x8,[x29,#-8] at init'  # stur x8,[x29,#-8]
    assert orig[6] == bl_(INIT_LO + 24, CHECK_FN), 'unexpected check call at init'
    # struct offsets differ between game versions (3.0.4: +0x408, 3.0.5: +0x40c): the game's own store of the first list entry (60) must match
    assert orig[5] == 0xB9000000 | ((ARR_OFF >> 2) << 10) | (22 << 5) | 8, 'ARR_OFF does not match the game\'s store of the first FPS entry'
    assert orig[18] == adrp(INIT_LO + 4 * 18, 19, G_PAGE), 'G_PAGE does not match the game\'s adrp at init'
    assert orig[19] == 0x91000000 | (G_LOW << 10) | (19 << 5) | 19, 'G_LOW does not match the game\'s add at init'
    code = []
    def emit(v):
        code.append(v)
    emit(orig[2])                                  # stur x8,[x29,#-8]   (stack canary, must run before any bl)
    emit(mov_w(0, 60))                             # mov w0,#60
    emit(bl_(a + 4 * len(code), CHECK_FN))         # bl check            -> w0 = display is ~120 Hz
    emit(0x2A0003F3)                               # mov w19,w0          (running count, starts as 0/1)
    emit(mov_w(0, 40))                             # mov w0,#40
    emit(bl_(a + 4 * len(code), CHECK_FN))         # bl check            -> w0 = 40 supported
    emit(0x91000000 | (ARR_OFF << 10) | (22 << 5) | 10)   # add x10,x22,#ARR_OFF   (array base)
    emit(mov_w(13, 120))
    emit(0xB9000000 | (10 << 5) | 13)              # str w13,[x10]        arr[0]=120 (overwritten if unsupported)
    emit(mov_w(13, 60))
    emit(STR_REG(13, 10, 19))                      # str w13,[x10,w19,uxtw#2]
    emit(0x11000400 | (19 << 5) | 19)              # add w19,w19,#1
    emit(mov_w(13, 40))
    emit(STR_REG(13, 10, 19))
    emit(0x0B000000 | (0 << 16) | (19 << 5) | 19)  # add w19,w19,w0       (+1 only if 40 supported)
    emit(mov_w(13, 30))
    emit(STR_REG(13, 10, 19))
    emit(0x11000400 | (19 << 5) | 19)              # add w19,w19,#1
    emit(0xB9000000 | (22 << 5) | 19)              # str w19,[x22]        count
    emit(adrp(a + 4 * len(code), 19, G_PAGE))   # adrp x19,#G_PAGE
    emit(0x91000000 | (G_LOW << 10) | (19 << 5) | 19)   # add x19,x19,#G_LOW
    assert len(code) <= 23
    while len(code) < 23:
        code.append(NOP)
    return code


def patch_blocks(d):
    for i in range(BLOCK_COUNT):
        lo = BLOCK_FIRST + i * BLOCK_STRIDE
        assert w(d, lo) == cmp_w(0, 30), 'label block %d not found' % i
        assert w(d, lo + 8) == mov_w(8, 0xf98)
        end_ne = lo + 48
        assert (w(d, end_ne) & 0xFF00001F) == 0x54000001, 'block %d tail is not b.ne' % i
        off = (w(d, end_ne) >> 5) & 0x7FFFF
        if off & 0x40000:
            off -= 1 << 19
        assert_t = end_ne + off * 4
        assert (w(d, lo + 12) & 0xFC000000) == 0x14000000
        o = w(d, lo + 12) & 0x3FFFFFF
        if o & (1 << 25):
            o -= 1 << 26
        done = lo + 12 + o * 4
        assert done == lo + 52, 'unexpected DONE target in block %d' % i
        seq = [
            cmp_w(20, 120), mov_w(8, LABEL_ID), None,
            cmp_w(20, 60), mov_w(8, 0xf97), None,
            cmp_w(20, 40), mov_w(8, 0x102c), None,
            cmp_w(20, 30), mov_w(8, 0xf98), None,
            NOP,
        ]
        for k, v in enumerate(seq):
            a = lo + 4 * k
            if k in (2, 5, 8):
                v = bcond(a, done, 0)      # b.eq DONE
            elif k == 11:
                v = bcond(a, assert_t, 1)  # b.ne ASSERT
            put(d, a, v)


def use(d):
    for cfg in CFGS:
        a = cfg['INIT_LO'] + 24
        x = w(d, a)
        if (x & 0xFC000000) != 0x94000000 or w(d, cfg['INIT_LO']) != 0x52800500:
            continue
        o = x & 0x3FFFFFF
        if o & (1 << 25):
            o -= 1 << 26
        if a + o * 4 == cfg['CHECK_FN']:
            globals().update(cfg)
            globals()['INIT_HI'] = cfg['INIT_LO'] + 0x58
            return
    raise AssertionError('unsupported libpayback3.so (not v3.0.3 / v3.0.4 / v3.0.5 / v3.0.6)')


def patch_so(data):
    d = bytearray(data)
    use(d)
    for a in range(CAVE_HOOK, CAVE_HOOK + 20, 4):
        assert w(d, a) == 0, 'hook cave not empty'
    for a in range(CAVE_STR, CAVE_STR + 12, 4):
        assert w(d, a) == 0, 'string cave not empty'
    assert w(d, CAVE_HOOK - 4) == 0xD65F03C0 and w(d, CAVE_STR - 4) == 0xD65F03C0
    assert w(d, LOOKUP) == 0x51151C09, 'lookup prologue changed'   # sub w9,w0,#0x547
    code = build_init(d)
    for i, v in enumerate(code):
        put(d, INIT_LO + 4 * i, v)
    patch_blocks(d)
    # phrase lookup hook: id 0x2000 -> "120"
    cave = [
        w(d, LOOKUP),                                    # sub w9,w0,#0x547   (the instruction the hook replaces)
        0x7100001F | (2 << 10) | (1 << 22),              # cmp w0,#2,lsl #12
        bcond(CAVE_HOOK + 8, CAVE_STR, 0),               # b.eq string cave
        b_(CAVE_HOOK + 12, LOOKUP + 4),                  # b LOOKUP+4         (any other id: original path)
        NOP,
    ]
    for i, v in enumerate(cave):
        put(d, CAVE_HOOK + 4 * i, v)
    put(d, CAVE_STR, 0x10000000 | (((8 >> 0) & 3) << 29) | ((8 >> 2) << 5) | 0)   # adr x0,#8  (-> the string)
    put(d, CAVE_STR + 4, 0xD65F03C0)                                             # ret
    d[CAVE_STR + 8:CAVE_STR + 12] = b'120\0'
    put(d, LOOKUP, b_(LOOKUP, CAVE_HOOK))
    return bytes(d)


def patch_apk(apk):
    out = apk + '.new'
    with zipfile.ZipFile(apk) as zi, zipfile.ZipFile(out, 'w') as zo:
        for info in zi.infolist():
            data = zi.read(info.filename)
            if info.filename == LIB:
                data = patch_so(data)
                print('patched', LIB, 'Target FPS: added 120')
            zo.writestr(info, data, compress_type=info.compress_type)
    os.replace(out, apk)


if __name__ == '__main__':
    if os.environ.get('P3_FPS120', '1') == '0':
        print('120 FPS option disabled'); sys.exit(0)
    patch_apk(sys.argv[1])

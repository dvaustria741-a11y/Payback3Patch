#!/usr/bin/env python3
"""Patch libpayback3.so (arm64, v3.0.4): knife hold pose stays on (weapon id 0x64).

Stock (anim builder 0x124a90, read from the lib): the held-weapon id [char+0x604] picks the arm-layer clips. Id 0x64 has two paths:
  [char+0x614] >= 1 : two-clip layer (43 + 45). The layer channel weight is stored as 1.0 (0x12649c), so the pose is always on.
  otherwise         : single clip 44 (or 44 + 44). Channel weight = ramp s12 from [char+0x5de] (0x125fc0), which is 0 when idle -> no layer -> the plain
                      run/idle pose with the knife just stuck in the hand (the "statue").
Now: both tests are bypassed, id 0x64 always takes the two-clip path (it is the path id 0x65 already uses, clips 51 + 52):
  0x126048  b.ge #0x126378  ->  b #0x126378   (always the two-clip block)
  0x126374  b.lt #0x12725c  ->  nop           (the attack-timer-negative branch falls into the same block)
The clips themselves (hold pose + slash) come from scripts/patch_anim.py / assets/knife.bin.
Every original word is checked first; any other build is left untouched. P3_KNIFE=0 disables.
"""
import os, struct, sys, zipfile

LIB = 'lib/arm64-v8a/libpayback3.so'
NOP = 0xD503201F
SITES = {
    # addr: (expected word, new word)
    0x126034: (0x794C2A68, None),   # ldrh w8,[x19,#0x614]
    0x126038: (0x79CCF269, None),   # ldrsh w9,[x19,#0x678]
    0x12603C: (0x13003D08, None),   # sxth w8,w8
    0x126040: (0x7100051F, None),   # cmp w8,#1
    0x126044: (0x37F81989, None),   # tbnz w9,#31,0x126374
    0x126048: (0x5400198A, 0x140000CC),   # b.ge 0x126378 -> b 0x126378
    0x126374: (0x5400774B, NOP),          # b.lt 0x12725c -> nop
    0x126378: (0x2A1F03F4, None),   # mov w20,wzr  (start of the two-clip block, must still be there)
}


def w(d, a):
    return struct.unpack_from('<I', d, a)[0]


def patch_so(data):
    d = bytearray(data)
    if not all(w(d, a) == o for a, (o, n) in SITES.items()):
        print('patch_knife: sites do not match (other game build?), lib left untouched')
        return bytes(d)
    for a, (o, n) in SITES.items():
        if n is not None:
            struct.pack_into('<I', d, a, n)
    print('patch_knife: weapon id 0x64 always uses the two-clip arm layer (2 words patched)')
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

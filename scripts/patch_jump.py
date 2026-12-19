#!/usr/bin/env python3
"""Patch libpayback3.so (arm64): play the jump clip (29) while walking/running too, not only when standing still.

The game creates a per-character jump event (fn 0x362d84 in v3.0.4) and stores at entry+0x10 a "standing still" flag:
    fmov s1,#0.25 ; fcmp s0,s1 ; cset w8,lt ; strb w8,[x21,#0x10]     (s0 = squared horizontal speed * 60^2 < 0.25)
The anim builder (0x362a64, called from the character anim function) returns "no jump anim" when that flag is 0,
so a jump while moving kept the run cycle in the air. We store 1 instead:
    cset w8,lt  ->  mov w8,#1
Site is found by its 4-instruction signature (must match exactly once), so it works on any build with the same codegen.
P3_RUNJUMP=0 disables.
"""
import os, struct, sys, zipfile

LIB = 'lib/arm64-v8a/libpayback3.so'
FMOV_S1_025 = 0x1E2A1001          # fmov s1, #0.25
FCMP_S0_S1 = 0x1E212000           # fcmp s0, s1
CSET_W8_LT = 0x1A9FA7E8           # cset w8, lt
STRB_W8_X21_10 = 0x390042A8       # strb w8, [x21, #0x10]
MOV_W8_1 = 0x52800028             # mov w8, #1
SIG = struct.pack('<4I', FMOV_S1_025, FCMP_S0_S1, CSET_W8_LT, STRB_W8_X21_10)


def find_site(d):
    hits, p = [], d.find(SIG)
    while p >= 0:
        hits.append(p + 8); p = d.find(SIG, p + 4)
    if len(hits) != 1:
        raise AssertionError('jump-event signature matched %d times (expected 1); wrong game version?' % len(hits))
    return hits[0]


def patch_so(data):
    d = bytearray(data)
    site = find_site(d)
    assert struct.unpack_from('<I', d, site)[0] == CSET_W8_LT
    struct.pack_into('<I', d, site, MOV_W8_1)
    print('patch_jump: site 0x%x cset w8,lt -> mov w8,#1' % site)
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
    if os.environ.get('P3_RUNJUMP', '1') == '0':
        print('patch_jump: disabled'); sys.exit(0)
    patch_apk(sys.argv[1])

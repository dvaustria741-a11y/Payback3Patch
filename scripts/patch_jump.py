#!/usr/bin/env python3
"""Patch libpayback3.so (arm64): jump while walking/running plays its own clip, standing jump keeps the stock clip 29.

Stock: the per-character jump event stores a "standing still" flag at entry+0x10 (fmov s1,#0.25 ; fcmp s0,s1 ; cset w8,lt ;
strb w8,[x21,#0x10]); the anim builder (0x362a64) returns false when it is 0, so a jump while moving kept the run cycle.
The caller (0x126be8) hard-codes clip 29 (mov w10,#0x1d at 0x126c5c).
Now (v3.0.4 sites, every word checked before writing):
  store site -> cave A: real flag saved at entry+0x11 (padding byte), entry+0x10 forced to 1 so the builder always succeeds
  builder    -> cave B: returns the clip id (29 standing, RUN_CLIP moving) instead of 1; x8 kept alive by moving a scratch to w3
  caller     -> mov w10,w0 (uses the returned clip id)
Moving jumps also skip the 12-tick fade-in (the builder's weight ramp): while airborne and moving, cave B forces weight 1.0 (s0=1, s2=2 before
the smoothstep) so the jump pose replaces the run cycle from takeoff instead of showing the run stride for most of a ~0.4s jump. Landing fade-out
and the standing jump are untouched. P3_JUMP_SNAP=0 keeps the old fade-in.
Playback time is scrubbed by jump progress, so the clip must keep the stock frame count/fps (patch_anim writes it into RUN_CLIP).
Other builds (store-site signature only): old behaviour, the stock clip 29 plays while moving too.
P3_RUNJUMP=0 disables; P3_RUN_JUMP_CLIP=<id> picks the clip slot (default 57, must match patch_anim).
"""
import os, struct, sys, zipfile

LIB = 'lib/arm64-v8a/libpayback3.so'
FMOV_S1_025 = 0x1E2A1001
FCMP_S0_S1 = 0x1E212000
CSET_W8_LT = 0x1A9FA7E8
STRB_W8_X21_10 = 0x390042A8
MOV_W8_1 = 0x52800028
SIG = struct.pack('<4I', FMOV_S1_025, FCMP_S0_S1, CSET_W8_LT, STRB_W8_X21_10)
RUN_CLIP = int(os.environ.get('P3_RUN_JUMP_CLIP', '57'))
SNAP = os.environ.get('P3_JUMP_SNAP', '1') != '0'

STORE = 0x362f9c
CAVE_A, CAVE_B = 0x551fd0, 0x551fe0
BUILDER = {0x362b2c: (0x529A5208, 0x529A5203), 0x362b30: (0x72A81468, 0x72A81463), 0x362b3c: (0x1E270104, 0x1E270064)}
RET1 = 0x362b5c
CALLER = 0x126c5c


def b(frm, to):
    return 0x14000000 | (((to - frm) // 4) & 0x3FFFFFF)


def find_site(d):
    hits, p = [], d.find(SIG)
    while p >= 0:
        hits.append(p + 8); p = d.find(SIG, p + 4)
    if len(hits) != 1:
        raise AssertionError('jump-event signature matched %d times (expected 1); wrong game version?' % len(hits))
    return hits[0]


def w(d, a):
    return struct.unpack_from('<I', d, a)[0]


def patch_so(data):
    d = bytearray(data)
    site = find_site(d)
    assert w(d, site) == CSET_W8_LT
    full = (site == STORE and w(d, RET1) == 0x52800020 and w(d, CALLER) == 0x528003AA
            and all(w(d, a) == o for a, (o, n) in BUILDER.items())
            and all(w(d, a) == 0 for a in range(CAVE_A, CAVE_B + 32, 4)))
    if not full:
        struct.pack_into('<I', d, site, MOV_W8_1)
        print('patch_jump: site 0x%x cset w8,lt -> mov w8,#1 (stock jump clip while moving; hook sites not matched)' % site)
        return bytes(d)
    caveA = [CSET_W8_LT, 0x390046A8, MOV_W8_1, b(CAVE_A + 12, STORE + 4)]
    # cave B: w0 = 29 if standing else RUN_CLIP; when moving and airborne (w10 = event word, negative until touchdown) force weight 1.0
    caveB = [0x39402509, 0x528003A0, 0x350000A9, 0x52800000 | (RUN_CLIP << 5), 0x36F8006A if SNAP else 0x14000003,
             0x1E2E1000, 0x1E201002, b(CAVE_B + 28, RET1 + 4)]
    for i, v in enumerate(caveA): struct.pack_into('<I', d, CAVE_A + 4 * i, v)
    for i, v in enumerate(caveB): struct.pack_into('<I', d, CAVE_B + 4 * i, v)
    struct.pack_into('<I', d, STORE, b(STORE, CAVE_A))
    for a, (o, n) in BUILDER.items(): struct.pack_into('<I', d, a, n)
    struct.pack_into('<I', d, RET1, b(RET1, CAVE_B))
    struct.pack_into('<I', d, CALLER, 0x2A0003EA)
    print('patch_jump: moving jump -> clip %d, standing jump -> stock clip 29' % RUN_CLIP)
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

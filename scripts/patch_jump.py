#!/usr/bin/env python3
"""Patch libpayback3.so (arm64): jump while walking/running plays its own clip, standing jump keeps the stock clip 29.

Stock: the per-character jump event stores a "standing still" flag at entry+0x10 (fmov s1,#0.25 ; fcmp s0,s1 ; cset w8,lt ;
strb w8,[x21,#0x10]); the anim builder (0x364adc) returns false when it is 0, so a jump while moving kept the run cycle.
The caller (0x127314) hard-codes clip 29 (mov w10,#0x1d at 0x127388).
Now (v3.0.4 sites, every word checked before writing):
  builder gate -> nop: the builder no longer returns false for a moving jump (the stock flag byte at event+0x10 is left alone)
  builder    -> cave B: returns the clip id (29 standing, RUN_CLIP moving) instead of 1; x8 kept alive by moving a scratch to w3
  caller     -> mov w10,w0 (uses the returned clip id)
Moving + airborne only (flag byte 0, landing word still negative): cave B also forces layer weight 1.0 (the pose replaces the run cycle from
takeoff, no 12-tick fade-in) and replaces the height-driven phase with time since takeoff: phase = min(1, ticks/128) (the tick is ~1/120 s, measured from recordings: a 32/64-tick clip finished early and froze on its last frame), so the whole clip
plays over ~1s, about the length of a real jump (0.6-1.0s). On touchdown the phase continues from the frame the jump had reached (landing tick instead of the stock stored phase, which made the pose flick) and the stock landing fade hands back to the run (no landing crouch).
Standing jump is untouched.
P3_JUMP_SNAP=0 keeps the old fade-in and height phase. P3_JUMP_TICKS_LOG2=N changes the duration (2**N ticks).
Other builds (store-site signature only): old behaviour, the stock clip 29 plays while moving too.
P3_RUNJUMP=0 disables; P3_RUN_JUMP_CLIP=<id> picks the clip slot (default 35, must match patch_anim; never 56-58 = weapon clips, never 10-28 = seated vehicle poses).
"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__))); from p3ver import A, F  # v3.0.6: A() maps 3.0.5 addresses, F() picks the _306 blob
import os, struct, sys, zipfile

LIB = 'lib/arm64-v8a/libpayback3.so'
FMOV_S1_025 = 0x1E2A1001
FCMP_S0_S1 = 0x1E212000
CSET_W8_LT = 0x1A9FA7E8
STRB_W8_X21_10 = 0x390042A8
MOV_W8_1 = 0x52800028
SIG = struct.pack('<4I', FMOV_S1_025, FCMP_S0_S1, CSET_W8_LT, STRB_W8_X21_10)
RUN_CLIP = int(os.environ.get('P3_RUN_JUMP_CLIP', '35'))
SNAP = os.environ.get('P3_JUMP_SNAP', '1') != '0'

STORE = A(0x365014)
CAVE_B = None        # 15 words appended to the patch_menu cave (3.0.5 has no 60-byte padding run), so this runs after patch_menu.py
MENU_CAVE, PHDR_NOTE = 0x5380000, 0x40 + 8 * 0x38
BUILDER_CBZ = A(0x364b18)   # cbz w9,<return false>: the 'standing still' byte (event+0x10) gate; nop'd so moving jumps get a layer too
BUILDER = {A(0x364ba4): (0x529A5208, 0x529A5203), A(0x364ba8): (0x72A81468, 0x72A81463), A(0x364bb4): (0x1E270104, 0x1E270064)}
RET1 = A(0x364bd4)
CALLER = A(0x127388)
CBZ_W9 = 0x340006A9; NOP = 0xD503201F
PHASE_FBITS = int(os.environ.get('P3_JUMP_TICKS_LOG2', '7'))   # moving jump plays over 2**N ticks from takeoff, default 128. The game tick runs ~120/s (measured from recordings), so ~1.07s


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
    global CAVE_B
    d = bytearray(data)
    nt = struct.unpack_from('<IIQQQQQQ', d, PHDR_NOTE)
    have_cave = nt[0] == 1 and nt[1] == 5 and nt[3] == MENU_CAVE and nt[2] + nt[5] == len(d)
    if have_cave: CAVE_B = MENU_CAVE + nt[5]
    site = find_site(d)
    assert w(d, site) == CSET_W8_LT
    full = (have_cave and site == A(0x365014) and w(d, RET1) == 0x52800020 and w(d, CALLER) == 0x528003AA and w(d, BUILDER_CBZ) == CBZ_W9
            and all(w(d, a) == o for a, (o, n) in BUILDER.items())
            )
    if not full:
        struct.pack_into('<I', d, site, MOV_W8_1)
        print('patch_jump: site 0x%x cset w8,lt -> mov w8,#1 (stock jump clip while moving; hook sites not matched)' % site)
        return bytes(d)
    scvtf = 0x1E020000 | ((64 - PHASE_FBITS) << 10) | (11 << 5) | 1   # scvtf s1, w11, #N
    # cave B (15 words). w0 = 29 if standing else RUN_CLIP (flag byte in w12). Moving: phase s1 = min(1, (end - start) / 2**N) with start at [x8-4] and
    # end = now (w9) while airborne (w10, the landing word, is negative) or the landing tick (w10) once landed, so the pose at touchdown is exactly the frame
    # the jump had reached (the stock landed path would use its own stored phase and the pose flicked). Airborne only: weight 1.0 (s0=1, s2=2).
    caveB = [0x3940210C,                      # 0  ldrb w12,[x8,#8]   stock 'standing still' byte
             0x528003A0,                      # 1  mov w0,#29
             0x35000000 | (12 << 5) | 12,     # 2  cbnz w12,end       standing -> stock clip, nothing else changes
             0x52800000 | (RUN_CLIP << 5),    # 3  mov w0,#RUN_CLIP
             0x7100015F if SNAP else 0x14000000 | 10,   # 4  cmp w10,#0 (N = airborne)      [SNAP off: b end]
             0x1A8AB129,                      # 5  csel w9,w9,w10,lt  end tick
             0xB85FC10B,                      # 6  ldur w11,[x8,#-4] jump start tick
             0x4B0B012B,                      # 7  sub w11,w9,w11
             scvtf,                           # 8  scvtf s1,w11,#N
             0x1E2E1004,                      # 9  fmov s4,#1.0
             0x1E247821,                      # 10 fminnm s1,s1,s4   clamp phase at 1.0
             0x5400006A,                      # 11 b.ge end          landed: keep the stock weight/fade
             0x1E2E1000,                      # 12 fmov s0,#1.0      airborne: weight 1.0
             0x1E201002,                      # 13 fmov s2,#2.0
             b(CAVE_B + 56, RET1 + 4)]        # 14 end
    n = nt[5] + 64                                    # 15 words + 1 pad: the cave stays 16-byte aligned for patch_knife
    d += struct.pack('<16I', *caveB, NOP)
    struct.pack_into('<QQ', d, PHDR_NOTE + 32, n, n)
    struct.pack_into('<I', d, BUILDER_CBZ, NOP)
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

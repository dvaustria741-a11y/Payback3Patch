#!/usr/bin/env python3
"""Patch libpayback3.so (arm64) inside split_config.arm64_v8a.apk: NO JITTER.

The game moves the camera by a sub-pixel offset every frame (a 64-point sequence, amplitude A = 1.5 at taa_scale 0.5) so that TAA can
rebuild detail from many frames. In the function at 0x3a4ec8 the amplitude is computed at 0x3a6f58:
    fmadd s1, s0, s2, s1        ; A = t * -0.3 + 1.5
and then multiplied into both table values (0x3a6f6c / 0x3a6f70) and stored as the jitter (also used for the projection translation and
the TAA push constants pc0.xy / pc1.xy). This patch replaces that one instruction with `movi d1, #0` (A = 0), so the jitter is exactly 0 on every
frame: the picture no longer moves between frames (no shimmer, no dotted pattern from the jitter).
Cost: TAA can no longer gather sub-pixel detail, so edges are not anti-aliased by the jitter and the half-size image is upsampled
without it (patch_shaders.py then uses a plain bilinear upsample for every pixel when P3_NO_JITTER=1). Best combined with NATIVE RES.
Site check: the instruction word at 0x3a6f58 must be the expected fmadd and the neighbouring words must match, otherwise nothing is changed
(v3.0.3 has other addresses: skipped). Env: P3_NO_JITTER (default 0 = off, 1 = on).
"""
import os, struct, sys, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from p3ver import V306

LIB = 'lib/arm64-v8a/libpayback3.so'
SITE = 0x3a6f58                  # file offset == vaddr (first LOAD segment maps offset 0 to vaddr 0)
CHECK = {0x3a6f54: 0x1e286800, SITE: 0x1f020401}
if V306:    # v3.0.6: same fadd/fmadd pair (vamap.py: 0x3a6f54 -> 0x3a71f0, 0x3a6f58 -> 0x3a71f4)
    SITE = 0x3a71f4
    CHECK = {0x3a71f0: 0x1e286800, SITE: 0x1f020401}
NEW = 0x2f00e401                 # movi d1, #0


def patch_so(data):
    d = bytearray(data)
    for off, want in CHECK.items():
        if off + 4 > len(d) or struct.unpack_from('<I', d, off)[0] != want:
            print('NO JITTER: site %#x changed (other game version?): skipped' % off); return bytes(d)
    struct.pack_into('<I', d, SITE, NEW)
    print('NO JITTER: jitter amplitude forced to 0 (fmadd -> movi d1,#0 at %#x)' % SITE)
    return bytes(d)


def patch_apk(apk):
    out = apk + '.new'
    with zipfile.ZipFile(apk) as zi, zipfile.ZipFile(out, 'w') as zo:
        for info in zi.infolist():
            data = zi.read(info.filename)
            if info.filename == LIB: data = patch_so(data)
            zo.writestr(info, data, compress_type=info.compress_type)
    os.replace(out, apk)


if __name__ == '__main__':
    if os.environ.get('P3_NO_JITTER', '0') != '1':
        print('NO JITTER disabled'); sys.exit(0)
    patch_apk(sys.argv[1])

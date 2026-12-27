#!/usr/bin/env python3
"""Patch libpayback3.so (arm64) inside split_config.arm64_v8a.apk: INDIRECT FULL (path tracing / indirect light at scene resolution).

The indirect-light targets (the path tracing / GI pass and the targets sized with it) are allocated as
    alloc_size * AGAPI_screen_taa_scale * INDIRECT_PASS_SCALE      (INDIRECT_PASS_SCALE = 0.5 hard-coded; it is the g_dynRes QUARTER tier)
i.e. a quarter of the screen's pixels at the stock taa scale: that noisy low-res image is temporally accumulated and upsampled, which is why
turning Path Tracing / Fog On makes the picture softer. The constant 0.5 is an `fmov s?, #0.5` in each of the three places that compute it
(they must stay equal, the game asserts that the g_dynRes tiers match):
    0x173ad0  fmov s0, #0.5   render-target creation (indirect targets, via s8 = taa_scale * 0.5)
    0x177f94  fmov s1, #0.5   g_dynRes[QUARTER] size asserts
    0x18a7a0  fmov s4, #0.5   g_dynRes tier table
This patch turns all three into `fmov ..., #1.0` (word + 0x20000), so the indirect targets are as large as the scene targets
(4x the indirect pixels: expect a big FPS cost with Path Tracing On). The fixed-size 0.25 targets (id 0x7a) are not touched.
Site check: the three words must be the exact stock `fmov #0.5` instructions, otherwise nothing is changed (v3.0.3: skipped).
Env: P3_INDIRECT_FULL (default 0 = off, 1 = on).
"""
import os, struct, sys, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from p3ver import V306

LIB = 'lib/arm64-v8a/libpayback3.so'
SITES = {0x173ad0: 0x1e2c1000, 0x177f94: 0x1e2c1001, 0x18a7a0: 0x1e2c1004}     # fmov s0/s1/s4, #0.5   (file offset == vaddr)
if V306:    # v3.0.6: the same three `fmov #0.5` words, mapped with tools/port/vamap.py
    SITES = {0x173b94: 0x1e2c1000, 0x178058: 0x1e2c1001, 0x18a864: 0x1e2c1004}
DELTA = 0x20000                                                                  # imm8 0x60 (0.5) -> 0x70 (1.0)


def patch_so(data):
    d = bytearray(data)
    for off, want in SITES.items():
        if off + 4 > len(d) or struct.unpack_from('<I', d, off)[0] != want:
            print('INDIRECT FULL: site %#x changed (other game version?): skipped' % off); return bytes(d)
    for off, want in SITES.items(): struct.pack_into('<I', d, off, want + DELTA)
    print('INDIRECT FULL: indirect-light scale 0.5 -> 1.0 at %s' % ', '.join('%#x' % o for o in SITES))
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
    if os.environ.get('P3_INDIRECT_FULL', '0') != '1':
        print('INDIRECT FULL disabled'); sys.exit(0)
    patch_apk(sys.argv[1])

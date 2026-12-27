#!/usr/bin/env python3
"""Patch libpayback3.so (arm64) inside split_config.arm64_v8a.apk: render the scene at full resolution (NATIVE RES).

The game keeps one float, AGAPI_screen_taa_scale (data word at vaddr 0x5d656c in v3.0.4, initial value 0.5). It is read in
exactly three places (0x173acc render-target creation, 0x177f98 the g_dynRes[QUARTER] size asserts, 0x18a790 the g_dynRes tier
table). Every scene target is allocated as  alloc_size * taa_scale  (the indirect-light targets as  alloc_size * taa_scale * 0.5),
and the TAA pass then upsamples that to the screen: that is the soft / grainy look. This patch sets the value to 1.0, so the scene
is drawn at the full allocated size (4x the pixels: expect a big FPS cost). Nothing is written at run time: it is a data constant.

EXPERIMENTAL: the TAA shader's jitter pattern was written for 0.5, so the result must be judged on a device.
Site check: the initial value must be 0.5 and the three loads must still be `ldr s,[xN,#0x56c]`, otherwise nothing is changed
(v3.0.3 has other addresses: skipped). Env: P3_NATIVE_RES (default 0 = off, 1 = on).
"""
import os, struct, sys, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from p3ver import V306

LIB = 'lib/arm64-v8a/libpayback3.so'
SCALE_VA = 0x5d656c
LOAD_SITES = (0x173ad8, 0x177fa0, 0x18a79c)      # the three `ldr s?,[x?,#0x56c]` (v3.0.5; the 0x75c this script used to check was the v3.0.4 value, so it skipped on 3.0.5)
LOAD_OFF = 0x56c
if V306:    # v3.0.6: same three loads, the data word moved (vamap.py: 0x5d656c -> 0x5d736c, ldr offset 0x56c -> 0x36c)
    SCALE_VA = 0x5d736c
    LOAD_SITES = (0x173b9c, 0x178064, 0x18a860)
    LOAD_OFF = 0x36c
NEW = 1.0


def v2f(d, va):
    phoff = struct.unpack_from('<Q', d, 0x20)[0]
    phnum, phes = struct.unpack_from('<H', d, 0x38)[0], struct.unpack_from('<H', d, 0x36)[0]
    for i in range(phnum):
        t, fl, off, v, pa, fs, ms, al = struct.unpack_from('<IIQQQQQQ', d, phoff + i * phes)
        if t == 1 and v <= va < v + fs: return off + va - v
    return None


def patch_so(data):
    d = bytearray(data)
    fo = v2f(d, SCALE_VA)
    if fo is None or struct.unpack_from('<f', d, fo)[0] != 0.5:
        print('NATIVE RES: taa_scale site not found (other game version?): skipped'); return bytes(d)
    for va in LOAD_SITES:
        w = struct.unpack_from('<I', d, va)[0]
        if (w & 0xFFC00000) != 0xBD400000 or ((w >> 10) & 0xFFF) != LOAD_OFF // 4:
            print('NATIVE RES: load site %#x changed: skipped' % va); return bytes(d)
    struct.pack_into('<f', d, fo, NEW)
    print('NATIVE RES: taa_scale 0.5 -> %.1f (file offset %#x)' % (NEW, fo))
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
    if os.environ.get('P3_NATIVE_RES', '0') != '1':
        print('NATIVE RES disabled'); sys.exit(0)
    patch_apk(sys.argv[1])

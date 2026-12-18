#!/usr/bin/env python3
"""Patch libpayback3.so (arm64) inside split_config.arm64_v8a.apk: global negative mip LOD bias.

VkSamplerCreateInfo is built on the stack at sp+0xc0; mipLodBias is sp+0xe.
At vaddr 0x163480 the game runs `stp w11, wzr, [sp,#0xe8]` (addressModeW, mipLodBias=0.0).
We jump to a 3-instruction cave (zero padding after a `ret` at 0x54c4a4):
    movz w10, #hi16(bias), lsl #16     ; w10 is dead here (rewritten by `cset w10` at 0x163484)
    stp  w11, w10, [sp,#0xe8]
    b    0x163484
No flags touched, no extra work per frame. Sites verified for Payback 3 v3.0.2 (versionCode 19) and v3.0.3 (versionCode 20).
Env: P3_MIP_BIAS (default 0 = off; -0.25 sharper but shimmers). Only values whose low 16 float bits are 0
are exact (-0.25, -0.5, -0.75, -1.0 ...); others are truncated.
"""
import os, struct, sys, zipfile

LIB = 'lib/arm64-v8a/libpayback3.so'
SITES = [(0x163480, 0x54c4a4), (0x1642f4, 0x552024), (0x164734, 0x551fc4)]
SITE_WORD = 0x29000000 | (0x3A << 15) | (31 << 10) | (31 << 5) | 11
RET = 0xD65F03C0


def find_site(d):
    for site, cave in SITES:
        if struct.unpack_from('<I', d, site)[0] != SITE_WORD:
            continue
        if struct.unpack_from('<7I', d, cave) != (0,) * 7:
            continue
        if struct.unpack_from('<I', d, cave - 4)[0] != RET:
            continue
        return site, cave
    raise AssertionError('no known patch site matches this libpayback3.so (wrong game version?)')


def b_insn(src, dst):
    off = (dst - src) // 4
    assert -(1 << 25) <= off < (1 << 25)
    return 0x14000000 | (off & 0x3FFFFFF)


def patch_so(data, bias):
    d = bytearray(data)
    SITE, CAVE = find_site(d)
    bits = struct.unpack('<I', struct.pack('<f', bias))[0] >> 16
    movz = 0x52A00000 | (bits << 5) | 10                      # movz w10, #bits, lsl #16
    stp = 0x29000000 | (0x3A << 15) | (10 << 10) | (31 << 5) | 11   # stp w11, w10, [sp,#0xe8]
    struct.pack_into('<3I', d, CAVE, movz, stp, b_insn(CAVE + 8, SITE + 4))
    struct.pack_into('<I', d, SITE, b_insn(SITE, CAVE))
    return bytes(d)


def patch_apk(apk, bias):
    out = apk + '.new'
    with zipfile.ZipFile(apk) as zi, zipfile.ZipFile(out, 'w') as zo:
        for info in zi.infolist():
            data = zi.read(info.filename)
            if info.filename == LIB:
                data = patch_so(data, bias)
                print('patched', LIB, 'mipLodBias =', bias)
            zo.writestr(info, data, compress_type=info.compress_type)
    os.replace(out, apk)


if __name__ == '__main__':
    bias = float(os.environ.get('P3_MIP_BIAS', '0'))
    if bias == 0.0:
        print('mip bias disabled'); sys.exit(0)
    patch_apk(sys.argv[1], bias)

#!/usr/bin/env python3
"""Emulates the FPS BOOST swap in the patched v3.0.4 libpayback3.so (Unicorn): runs the real h_shader code from the cave against a fake
VkShaderModuleCreateInfo, with malloc / memcpy / vkCreateShaderModule stubbed. Checks: On swaps exactly the modules in the table (by size + hash),
Off and non-matching modules stay bit-exact (only the sentinel replacement, in place), a same-size module with other contents is not swapped, a
missing table / malloc failure keeps the stock module, and the sentinel loop runs on the replacement.
usage: test_hook.py <orig split.apk> <patched split.apk (after patch_licm)> <base.apk with the final Shaders.pack>
"""
import os, struct, sys, zipfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'scripts'))
import patch_menu as M, patch_licm as L
from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE, UcError
from unicorn.arm64_const import *

orig_apk, new_apk, base_apk = sys.argv[1:4]
orig = zipfile.ZipFile(orig_apk).read(M.LIB)
lib = bytearray(zipfile.ZipFile(new_apk).read(M.LIB))
M.use_version(bytearray(orig))
ent = L.read_pack(zipfile.ZipFile(base_apk).read(L.PACK))
nt = struct.unpack_from('<IIQQQQQQ', lib, M.PHDR_NOTE)
cave_off, cave_sz = nt[2], nt[5]
call = M.SHADER_CALLS[0]
h_shader = call + 4 * (((M.w(lib, call) & 0x3FFFFFF) ^ 0x2000000) - 0x2000000)
BSS, VAL_LICM, VAL_GRAIN, VAL_SHARP, VAL_SHON = M.BSS, M.VAL_LICM, M.VAL_GRAIN, M.VAL_SHARP, M.VAL_SHON
HEAP, STACK, CI, BUF = 0x10000000, 0x7F000000, 0x20000000, 0x30000000
variants = None


def f32(x): return struct.unpack('<I', struct.pack('<f', x))[0]


def run(module, on=True, grain=0, sharp=0, slot=None, sh=0, malloc_fail=False, null_code=False):
    uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    cave = bytearray(lib[cave_off:cave_off + cave_sz])
    if slot is not None: struct.pack_into('<Q', cave, 0, slot)
    uc.mem_map(M.CAVE, (cave_sz + 0xFFF) & ~0xFFF); uc.mem_write(M.CAVE, bytes(cave))
    uc.mem_map(BSS & ~0xFFF, 0x3000)
    uc.mem_write(BSS, struct.pack('<I', 3))                                   # bit0 loaded (ensure returns at once), bit1 table built
    uc.mem_write(BSS + VAL_LICM, struct.pack('<I', 1 if on else 0)); uc.mem_write(BSS + VAL_SHON, struct.pack('<I', sh))
    uc.mem_write(BSS + VAL_GRAIN, struct.pack('<I', grain)); uc.mem_write(BSS + VAL_SHARP, struct.pack('<I', sharp))
    uc.mem_map(0x5B3000, 0x3000)                                              # PLT area (stubs are intercepted)
    uc.mem_map(HEAP, 0x800000); uc.mem_map(STACK, 0x10000); uc.mem_map(CI, 0x1000); uc.mem_map(BUF, 0x400000)
    uc.mem_write(BUF, module)
    uc.mem_write(CI, struct.pack('<IIQIIQQ', 16, 0, 0, 0, 0, len(module), 0 if null_code else BUF))   # flags at +0x10, codeSize +0x18, pCode +0x20
    st = {'heap': HEAP, 'done': False, 'malloc': 0, 'ret': None}

    def hook(uc, addr, size, _):
        if addr == M.PLT_MALLOC:
            st['malloc'] += 1
            n = uc.reg_read(UC_ARM64_REG_X0)
            p = 0 if malloc_fail else st['heap']
            if p: st['heap'] += (n + 15) & ~15
            uc.reg_write(UC_ARM64_REG_X0, p); uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_X30))
        elif addr == M.PLT_MEMCPY:
            d, s, n = (uc.reg_read(r) for r in (UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2))
            uc.mem_write(d, bytes(uc.mem_read(s, n))); uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_X30))
        elif addr == M.PLT_CREATE_SHADER:
            st['done'] = True; st['x1'] = uc.reg_read(UC_ARM64_REG_X1); st['x0'] = uc.reg_read(UC_ARM64_REG_X0); uc.emu_stop()
    uc.hook_add(UC_HOOK_CODE, hook, begin=0x5B3000, end=0x5B6000)
    for r, v in ((UC_ARM64_REG_X0, 0x1111), (UC_ARM64_REG_X1, CI), (UC_ARM64_REG_X2, 0x2222), (UC_ARM64_REG_X3, 0x3333),
                 (UC_ARM64_REG_SP, STACK + 0x8000), (UC_ARM64_REG_X30, 0x4444)):
        uc.reg_write(r, v)
    uc.emu_start(h_shader, 0, count=20_000_000)
    assert st['done'], 'did not reach vkCreateShaderModule'
    assert st['x1'] == CI and st['x0'] == 0x1111, 'argument registers not preserved'
    size, code = struct.unpack('<QQ', bytes(uc.mem_read(CI + 0x18, 16)))
    return st, size, code, bytes(uc.mem_read(code, size)) if code else None, bytes(uc.mem_read(BUF, len(module)))


def expect(module, grain, sharp):
    w = list(struct.unpack('<%dI' % (len(module) // 4), module))
    g, s = f32([1.0, 0.0][grain]), f32([0.0, 2.0][sharp])
    return struct.pack('<%dI' % len(w), *[g if x == L.PS.SENT_GRAIN else s if x == L.PS.SENT_SHARP else x for x in w])


# the table the patch_licm step appended
slot = struct.unpack_from('<Q', lib, cave_off)[0]
count, total = struct.unpack_from('<II', lib, cave_off + slot)
tab = bytes(lib[cave_off + slot:cave_off + slot + total])
entries = [struct.unpack_from('<IIII', tab, 16 + 16 * k) for k in range(count)]
assert total == len(tab) and count > 0
by_key = {(sz, h): (ns, tab[o:o + ns]) for sz, h, ns, o in entries if not ns >> 31}
sh_key = {(sz, h): (ns & 0x7FFFFFFF, tab[o:o + (ns & 0x7FFFFFFF)]) for sz, h, ns, o in entries if ns >> 31}
assert sh_key and all(not (ns >> 31) for sz, h, ns, o in entries[len(sh_key):]) and all(ns >> 31 for sz, h, ns, o in entries[:len(sh_key)]), 'shadow entries must come first'
ok = n_swap = n_sh = 0
print('table: %d modules (%d SHADOWS Off), %d bytes, slot offset 0x%x' % (count, len(sh_key), total, slot))
for name, blob in sorted(ent.items()):
    key = (len(blob), L.fnv(blob))
    for on, sh in ((1, 0), (0, 1), (1, 1), (0, 0)):
        for grain, sharp in ((0, 0), (1, 1)):
            st, size, code, got, buf = run(blob, bool(on), grain, sharp, sh=sh)
            rep_ = sh_key.get(key) if sh else None
            if rep_ is None and on: rep_ = by_key.get(key)
            if rep_ is not None:
                ns, r = rep_
                assert size == ns and code != BUF and st['malloc'] == 1, (name, on, sh, 'not swapped')
                assert got == expect(r, grain, sharp), (name, 'replacement content / sentinel replacement wrong')
                assert buf == blob, (name, 'original buffer was modified')
                n_swap += 1; n_sh += bool(sh and key in sh_key)
            else:
                assert size == len(blob) and code == BUF and st['malloc'] == 0, (name, on, sh, 'swapped but not in the table')
                assert got == expect(blob, grain, sharp)
            ok += 1
print('every module of the pack x (FPS BOOST, SHADOWS Off) = 4 combos x 2: %d runs, %d swaps (%d shadow variants), Off/Off untouched' % (ok, n_swap, n_sh))
# edge cases on the first table module
sz, h, ns, o = [e for e in entries if not e[2] >> 31][0]
name = next(n for n, b in ent.items() if (len(b), L.fnv(b)) == (sz, h)); blob = ent[name]
bad = bytearray(blob); bad[-4] ^= 1                                                         # same size, other contents
st, size, code, got, buf = run(bytes(bad), True); assert code == BUF and st['malloc'] == 0, 'hash mismatch was swapped'
st, size, code, got, buf = run(blob, True, malloc_fail=True); assert code == BUF and size == len(blob), 'malloc failure must keep the stock module'
st, size, code, got, buf = run(blob, True, slot=0); assert code == BUF and st['malloc'] == 0, 'no table: must not swap'
st, size, code, got, buf = run(blob, True, null_code=True); assert code == 0, 'null pCode must be left alone'
print('edge cases ok (hash mismatch, malloc failure, no table, null pCode)')

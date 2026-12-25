#!/usr/bin/env python3
"""Coverage probe for libpayback3.so (arm64): counts how often each physics / character function is entered and
writes the counters to /storage/emulated/0/Download/P3Probe.bin (needs the game's storage permission).

Purpose: find the code that decides "this car hit ragdolls the character". Take one probe file from a session where a car hit
ragdolled someone and one where it did not; functions that only run (or run much more often) in the first are the candidates.

File layout (little endian): 'PRB1', u32 N, N x u32 function address, N x u32 call count. Rewritten every 65536 probed calls
(all counters together), so after a hit wait ~30 s, then quit the game and copy the file.

How: every function inside RANGES (found from .eh_frame, not guessed) whose first instruction is position independent gets its
first word replaced by `b trampoline`. The trampoline (in the patch_menu cave) bumps counter i, bumps the global tick, every
65536th tick saves lr and calls the dump routine (which saves x0-x9 and q0-q7, takes a lock, fopen/fwrite/fclose), runs the displaced
first instruction and jumps back to function+4. x16/x17 are the only scratch registers used (IP0/IP1, free at a function entry).
Functions whose first word is pc-relative (adr/adrp/b/bl/cbz/tbz/b.cond/ldr literal) or touches x16/x17 are skipped.

Runs after the other lib patches (appends to the patch_menu cave). P3_PROBE=0 disables. Not tested on a device.
"""
import os, struct, sys, zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import patch_menu as M
from patch_menu import (Asm, b_, w, put, add_w_i, add_x_i, ldr_x_post, str_x_pre, movz_w, mov_x, ldr_x, str_x)

LIB = 'lib/arm64-v8a/libpayback3.so'
PHDR_NOTE = M.PHDR_NOTE
CAVE_VADDR = 0x5380000
PHDR_LOAD3 = 0x40 + 3 * 0x38          # the .bss PT_LOAD (patch_menu extends its p_memsz)
# (start, end) ranges scanned for functions: Phys.c + character events, the object/bone code, RigidBody.c, vehicle block
RANGES = [(0x35a000, 0x380000), (0x3d5000, 0x3e4000), (0x344000, 0x346000), (0x2b6000, 0x2b7000), (0x40f000, 0x412000)]
MIN_SIZE = 0x14
MAX_FUNCS = int(os.environ.get('P3_PROBE_MAX', '400'))
TICK_MASK_LOG2 = 16
OUT_PATH = b'/storage/emulated/0/Download/P3Probe.bin\0'
PLT_FOPEN, PLT_FWRITE, PLT_FCLOSE = 0x5b57e0, 0x5b5a70, 0x5b5800   # verified against .rela.plt order (stub = 0x5b55c0 + 16*i)


def stp_q(rt, rt2, rn, off): return 0xAD000000 | (((off // 16) & 0x7F) << 15) | (rt2 << 10) | (rn << 5) | rt
def ldp_q(rt, rt2, rn, off): return 0xAD400000 | (((off // 16) & 0x7F) << 15) | (rt2 << 10) | (rn << 5) | rt
def stp_x(rt, rt2, rn, off): return 0xA9000000 | (((off // 8) & 0x7F) << 15) | (rt2 << 10) | (rn << 5) | rt
def ldp_x(rt, rt2, rn, off): return 0xA9400000 | (((off // 8) & 0x7F) << 15) | (rt2 << 10) | (rn << 5) | rt
def ldaxr_w(rt, rn): return 0x885FFC00 | (rn << 5) | rt
def stlxr_w(rs, rt, rn): return 0x8800FC00 | (rs << 16) | (rn << 5) | rt
def stlr_wzr(rn): return 0x889FFC1F | (rn << 5)
LDR_W17_X16, STR_W17_X16 = 0xB9400211, 0xB9000211
TST_W17_MASK = 0x72000000 | ((TICK_MASK_LOG2 - 1) << 10) | (17 << 5) | 31        # ands wzr, w17, #(2**16 - 1)
BNE_PLUS4 = 0x54000000 | (4 << 5) | 1                                           # b.ne .+16
ADD_W17 = add_w_i(17, 17, 1)
SP = 31


def functions(d):
    """(start, size) of every function from .eh_frame_hdr (binary search table + FDEs)."""
    H = 0xa7ce8
    assert d[H] == 1 and d[H + 1] == 0x1b and d[H + 2] == 0x03 and d[H + 3] == 0x3b, '.eh_frame_hdr encoding changed'
    cnt = struct.unpack_from('<I', d, H + 8)[0]
    out = []
    for i in range(cnt):
        _, fde = struct.unpack_from('<ii', d, H + 12 + 8 * i)
        fde += H
        pcb = struct.unpack_from('<i', d, fde + 8)[0] + fde + 8
        out.append((pcb, struct.unpack_from('<I', d, fde + 12)[0]))
    return out


def position_independent(x):
    if (x & 0x1F000000) == 0x10000000: return False                     # adr / adrp
    if (x & 0x7C000000) == 0x14000000: return False                     # b / bl
    if (x & 0x7E000000) == 0x34000000: return False                     # cbz / cbnz
    if (x & 0x7E000000) == 0x36000000: return False                     # tbz / tbnz
    if (x & 0xFF000010) == 0x54000000: return False                     # b.cond
    if (x & 0x3B000000) == 0x18000000: return False                     # ldr literal (incl. prfm / simd)
    for sh in (0, 5, 10, 16):                                           # Rd / Rn / Rt2 / Rm fields: no x16 / x17
        if ((x >> sh) & 31) in (16, 17): return False
    return True


def pick(d):
    fs = []
    for a, sz in sorted(set(functions(d))):
        if sz < MIN_SIZE or not any(lo <= a < hi for lo, hi in RANGES): continue
        x = w(d, a)
        if position_independent(x): fs.append((a, x))
    return fs[:MAX_FUNCS]


def build(base, funcs, cnt, tick, flag):
    n = len(funcs)
    a = Asm(base)
    # ---------------- dump routine: preserves x0-x9, x29, x30, q0-q7; everything else is caller-saved scratch ----------------
    a.label('dump')
    a.w(0xD10003FF | (0xF0 << 10))                                        # sub sp, sp, #0xF0
    a.w(stp_x(29, 30, SP, 0x00)); a.w(stp_x(0, 1, SP, 0x10)); a.w(stp_x(2, 3, SP, 0x20)); a.w(stp_x(4, 5, SP, 0x30))
    a.w(stp_x(6, 7, SP, 0x40)); a.w(stp_x(8, 9, SP, 0x50))
    for i in range(4): a.w(stp_q(2 * i, 2 * i + 1, SP, 0x70 + 0x20 * i))
    a.addr(9, flag)
    a.w(ldaxr_w(10, 9)); a.cbnz_w(10, 'd_exit')
    a.w(movz_w(10, 1)); a.w(stlxr_w(11, 10, 9)); a.cbnz_w(11, 'd_exit')   # someone else is dumping (or lost the race): skip
    a.adr(0, 'path'); a.adr(1, 'mode'); a.bl(PLT_FOPEN); a.cbz(0, 'd_unlock')
    a.w(str_x(0, SP, 0x60))
    a.adr(0, 'hdr'); a.w(movz_w(1, 1)); a.w(movz_w(2, 8)); a.w(ldr_x(3, SP, 0x60)); a.bl(PLT_FWRITE)
    a.adr(0, 'addrs'); a.w(movz_w(1, 4)); a.w(movz_w(2, n)); a.w(ldr_x(3, SP, 0x60)); a.bl(PLT_FWRITE)
    a.addr(0, cnt); a.w(movz_w(1, 4)); a.w(movz_w(2, n)); a.w(ldr_x(3, SP, 0x60)); a.bl(PLT_FWRITE)
    a.w(ldr_x(0, SP, 0x60)); a.bl(PLT_FCLOSE)
    a.label('d_unlock')
    a.addr(9, flag); a.w(stlr_wzr(9))
    a.label('d_exit')
    for i in range(4): a.w(ldp_q(2 * i, 2 * i + 1, SP, 0x70 + 0x20 * i))
    a.w(ldp_x(8, 9, SP, 0x50)); a.w(ldp_x(6, 7, SP, 0x40)); a.w(ldp_x(4, 5, SP, 0x30)); a.w(ldp_x(2, 3, SP, 0x20))
    a.w(ldp_x(0, 1, SP, 0x10)); a.w(ldp_x(29, 30, SP, 0x00))
    a.w(0x910003FF | (0xF0 << 10))                                        # add sp, sp, #0xF0
    a.w(M.RET)
    # ---------------- one trampoline per probed function ----------------
    for i, (fa, orig) in enumerate(funcs):
        a.label('t%d' % i)
        a.addr(16, cnt + 4 * i); a.w(LDR_W17_X16); a.w(ADD_W17); a.w(STR_W17_X16)
        a.addr(16, tick); a.w(LDR_W17_X16); a.w(ADD_W17); a.w(STR_W17_X16)
        a.w(TST_W17_MASK); a.w(BNE_PLUS4)
        a.w(str_x_pre(30, SP, -16)); a.bl('dump'); a.w(ldr_x_post(30, SP, 16))
        a.w(orig); a.b(fa + 4)
    # ---------------- data ----------------
    a.label('hdr'); a.w(0x31425250); a.w(n)                                # 'PRB1', N
    a.label('addrs')
    for fa, _ in funcs: a.w(fa)
    a.label('path')
    s = OUT_PATH + b'\0' * (-len(OUT_PATH) % 4)
    for i in range(0, len(s), 4): a.w(struct.unpack_from('<I', s, i)[0])
    a.label('mode'); a.w(struct.unpack('<I', b'wb\0\0')[0])
    return a.finish(), a.labels


def patch_so(data):
    d = bytearray(data)
    nt = struct.unpack_from('<IIQQQQQQ', d, PHDR_NOTE)
    if nt[0] == 4:
        print('patch_probe: patch_menu cave not present, skipped'); return bytes(d)
    assert nt[0] == 1 and nt[1] == 5 and nt[3] == CAVE_VADDR, 'phdr #8 is not the patch_menu cave'
    off, filesz = nt[2], nt[5]
    assert nt[6] == filesz and off + filesz == len(d), 'menu cave is not the last thing in the lib file'
    pad = -filesz % 16                       # earlier patches leave the cave end at any multiple of 4: pad (never executed) to 16
    d += b'\0' * pad; filesz += pad
    base = CAVE_VADDR + filesz
    assert base % 16 == 0
    funcs = pick(d)
    assert len(funcs) > 20, 'too few probe functions (%d)' % len(funcs)
    # counters live in a .bss extension right after the current end of the .bss segment
    _, _, _, bva, _, _, bmem, _ = struct.unpack_from('<IIQQQQQQ', d, PHDR_LOAD3)
    cnt = (bva + bmem + 15) & ~15
    tick = cnt + 4 * len(funcs); flag = tick + 4
    add = flag + 4 - (bva + bmem)
    assert bva + bmem + add + 0x100 <= CAVE_VADDR, 'no room between .bss and the cave'
    words, L = build(base, funcs, cnt, tick, flag)
    code = struct.pack('<%dI' % len(words), *words)
    assert filesz + len(code) <= 0x20000, 'cave too large'
    d += code
    struct.pack_into('<QQ', d, PHDR_NOTE + 32, filesz + len(code), filesz + len(code))      # p_filesz, p_memsz of the cave
    struct.pack_into('<Q', d, PHDR_LOAD3 + 0x28, bmem + add)                                 # p_memsz of .bss
    for i, (fa, orig) in enumerate(funcs):
        assert w(d, fa) == orig
        put(d, fa, b_(fa, L['t%d' % i]))
    print('patch_probe: %d functions probed, counters at 0x%x, output /storage/emulated/0/Download/P3Probe.bin' % (len(funcs), cnt))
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
    if os.environ.get('P3_PROBE', '1') == '0':
        print('patch_probe: disabled'); sys.exit(0)
    patch_apk(sys.argv[1])

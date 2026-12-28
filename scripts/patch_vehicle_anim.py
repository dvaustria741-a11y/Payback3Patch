#!/usr/bin/env python3
"""Patch libpayback3.so (arm64, v3.0.6 only): car ENTER animation (milestone 1; exit and NPC re-entry come later).

Read from the real lib:
  * Entering a vehicle: the per-character action handler 0x1e8a10 walks the character to the door (action 9), and as soon as it is within 1.6 of the entry point
    it calls 0x1e8f6c at 0x1e8b38, which attaches the character to the seat in one step (0x351b0c: ped+0x648 = vehicle, ped+0x650.. = seat position and
    rotation in the vehicle frame). That is the instant "teleport into the seat".
  * The seated pose of a car (slot 10 clip) is looked up in the anim builder (0x125254..0x12c4c4) as frame (steer + 0.5) * (frames - 1), s8 = steer / 2.
    patch_anim.py extends clip 10 to 213 frames: the 16 stock steering frames, then ENTER_L / ENTER_R / EXIT_L / EXIT_R (tools/anim/make_vehicle.py), baked
    relative to the seat and ending exactly on the straight-ahead frame (7.5).
What this patch does:
  1. 0x1e8b38: the call goes through a small routine that makes the original attach call, then, if the character is now in a vehicle, remembers (CPU counter)
     that it started entering and from which side (sign of ped+0x650 = seat x: < 0 left door, else right door). State: 16 x 16 bytes at .bss + 0xf00 (the last 256 bytes of the zero page), hashed by
     the character pointer like the knife patch does.
  2. 0x1257f8 (builder, seated pose phase): for clip 10 with the extended 213 frames, the frame is chosen here. Normal: the steering frames 0..15 (same value as before).
     While an enter is running: ENTER segment frame = elapsed seconds * 30, and when it has finished the state is cleared and the steering frame takes over.
Any other clip (bikes, clip 24/27 ...) and an unpatched animation file (frame count != 213) take the stock instruction. P3_VEH_ANIM=0 disables.
Needs the cave from patch_menu.py (appends to it) and `pip install keystone-engine` (the code is written as assembly below).
"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__))); from p3ver import A, F
import os, struct, sys, zipfile
import patch_menu as M
from patch_menu import b_, bl_, w, put

LIB = M.LIB
PHDR_NOTE = M.PHDR_NOTE
CAVE = 0x5380000
STATE = A(0x537de58) + 0xF00            # .bss zero page of patch_menu: radio 0x400.., camera 0x580, knife 0x600..0x700, helmet 0x700, wheel 0x768, trace 0x8a8..0xe00, health/minimap 0xe00..0xea8; 0xf00..0x1000 is free
STATE_BYTES = 16 * 16
assert (STATE - A(0x537de58)) + STATE_BYTES <= M.MEMSZ_ADD, 'vehicle anim state outside the zero page'
HOOK, HOOK_WORD, BACK, BACK_WORD = 0x1257f8, 0x1E202900, 0x1257FC, 0x1E220101    # fadd s0, s8, s0 / scvtf s1, w8
ENTER_CALL, ENTER_WORD = 0x1E8B38, 0x9400010D                                    # bl 0x1e8f6c
ATTACH = 0x1E8F6C
SEGMENTS = [(16, 63), (79, 47), (126, 51), (177, 36)]                            # ENTER_L, ENTER_R, EXIT_L, EXIT_R (vehicle_clips.json)
TOTAL = 213
CHECKS = {HOOK: HOOK_WORD, BACK: BACK_WORD, ENTER_CALL: ENTER_WORD}


def source(base, enter_abs=None):
    page, lo = STATE & ~0xFFF, STATE & 0xFFF
    seg = '\n'.join('    .word %d, %d' % s for s in SEGMENTS)
    return f"""
hook:
    sub   x9, x20, x22
    cmp   x9, #0xf0
    b.ne  stock
    cmp   w8, #{TOTAL - 13}
    b.lt  stock
    stp   x14, x15, [sp, #-48]!
    stp   d4, d5, [sp, #16]
    str   d6, [sp, #32]
    ldr   x9, [sp, #{0x1E8 + 48}]
    eor   x12, x9, x9, lsr #6
    ubfx  x12, x12, #4, #4
    adrp  x13, #{page}
    add   x13, x13, #{lo}
    add   x13, x13, x12, lsl #4
    ldr   w12, [x13, #8]
    cbz   w12, steer
    ldr   x15, [x13]
    mrs   x9, cntvct_el0
    sub   x9, x9, x15
    mrs   x15, cntfrq_el0
    ucvtf d4, x9
    ucvtf d5, x15
    fdiv  d4, d4, d5
    fcvt  s4, d4
    mov   w14, #30
    scvtf s5, w14
    fmul  s4, s4, s5
    sub   w12, w12, #1
    adr   x14, segtab
    add   x14, x14, x12, lsl #3
    ldp   w12, w15, [x14]
    sub   w15, w15, #1
    scvtf s5, w15
    fcmp  s4, s5
    b.ge  finish
    scvtf s6, w12
    fadd  s4, s4, s6
    b     emit
finish:
    str   wzr, [x13, #8]
steer:
    fmov  s4, #0.5
    fadd  s4, s8, s4
    fmov  s5, #15.0
    fmul  s4, s4, s5
    movi  d6, #0
    fmaxnm s4, s4, s6
    fminnm s4, s4, s5
emit:
    mov   w14, #0xd70a
    movk  w14, #0x3c23, lsl #16
    fmov  s5, w14
    fadd  s4, s4, s5
    scvtf s5, w8
    fdiv  s0, s4, s5
    ldp   d4, d5, [sp, #16]
    ldr   d6, [sp, #32]
    ldp   x14, x15, [sp], #48
    b     #{BACK}
stock:
    fadd  s0, s8, s0
    b     #{BACK}
segtab:
{seg}
enter:
    stp   x29, x30, [sp, #-48]!
    mov   x29, sp
    stp   x19, x20, [sp, #16]
    str   x21, [sp, #32]
    bl    #{ATTACH}
    ldr   x8, [x19, #0x648]
    cbz   x8, e_done
    ldr   s0, [x19, #0x650]
    fcmp  s0, #0.0
    mov   w9, #2
    mov   w10, #1
    csel  w9, w10, w9, lt
    eor   x10, x19, x19, lsr #6
    ubfx  x10, x10, #4, #4
    adrp  x11, #{page}
    add   x11, x11, #{lo}
    add   x11, x11, x10, lsl #4
    mrs   x12, cntvct_el0
    str   x12, [x11]
    str   w9, [x11, #8]
e_done:
    ldr   x21, [sp, #32]
    ldp   x19, x20, [sp, #16]
    ldp   x29, x30, [sp], #48
    ret
"""


def assemble(base):
    from keystone import Ks, KS_ARCH_ARM64, KS_MODE_LITTLE_ENDIAN
    ks = Ks(KS_ARCH_ARM64, KS_MODE_LITTLE_ENDIAN)
    src = source(base)
    enc, _ = ks.asm(src, base)
    code = bytes(enc)
    labels, pc = {}, base          # every instruction is 4 bytes, a .word line holds two words
    for line in src.strip().splitlines():
        t = line.strip()
        if not t: continue
        if t.endswith(':'): labels[t[:-1]] = pc; continue
        pc += 4 * len(t[5:].split(',')) if t.startswith('.word') else 4
    assert pc - base == len(code), (pc - base, len(code))
    return code, labels


def patch_so(data):
    d = bytearray(data)
    if not all(len(d) > x + 4 and w(d, x) == v for x, v in CHECKS.items()):
        print('patch_vehicle_anim: sites do not match (not v3.0.6?), lib left untouched'); return bytes(d)
    nt = struct.unpack_from('<IIQQQQQQ', d, PHDR_NOTE)
    if nt[0] == 4:
        print('patch_vehicle_anim: patch_menu cave not present (P3_RUNTIME=0), skipped'); return bytes(d)
    assert nt[0] == 1 and nt[1] == 5 and nt[3] == CAVE, 'phdr #8 is not the patch_menu cave'
    off, filesz = nt[2], nt[5]
    assert nt[6] == filesz and off + filesz == len(d), 'menu cave is not the last thing in the lib file'
    base = CAVE + filesz
    assert base % 16 == 0
    code, L = assemble(base)
    code += b'\0' * (-len(code) % 16)     # the next patch appends to the cave and asserts 16-byte alignment
    assert filesz + len(code) <= 0x3000 + 0x2000 + 0x4000, 'cave too large'
    d += code
    struct.pack_into('<QQ', d, PHDR_NOTE + 32, filesz + len(code), filesz + len(code))
    put(d, HOOK, b_(HOOK, L['hook']))
    put(d, ENTER_CALL, bl_(ENTER_CALL, L['enter']))
    print('patch_vehicle_anim: car enter animation (ENTER_L / ENTER_R), %d bytes of cave' % len(code))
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
    if os.environ.get('P3_VEH_ANIM', '1') == '0':
        print('patch_vehicle_anim: disabled'); sys.exit(0)
    try:
        import keystone  # noqa: F401
    except ImportError:
        print('patch_vehicle_anim: keystone-engine not installed (pip install keystone-engine), skipped'); sys.exit(0)
    patch_apk(sys.argv[1])

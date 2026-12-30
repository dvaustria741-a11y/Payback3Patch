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
     that it started entering and from which side (sign of ped+0x650 = seat x: < 0 left door, else right door). State: 8 x 16 bytes at .bss + 0xf00 (the last 256 bytes of the zero page, the rest of it belongs to other patches), hashed by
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
STATE_BYTES = 8 * 16                    # 8 entries of 16 bytes (hashed by the character pointer), then 4 log counters
CNT = STATE + STATE_BYTES               # 4 log budget counters (dispatcher, anim, builder hits, spare), then 2 (attach log: non-player, player), then the 32 byte SAVE slot
SAVE = CNT + 32                         # wrapper state (96 bytes; [44] seat lateral position minus the mean of the seats, [72] seat record pointer + 0x28, [80] vehicle class bytes): [0] original return address, [8] player flag mask, [16] ped pointer, [24] seat id, [32..44) seat record x y z (vehicle local),
                                        # [48..60) ped position before the attach, [60..72) vehicle position before the attach
assert (SAVE - A(0x537de58)) + 96 <= M.MEMSZ_ADD, 'vehicle anim state outside the zero page'
HOOK, HOOK_WORD, BACK, BACK_WORD = 0x1257f8, 0x1E202900, 0x1257FC, 0x1E220101    # fadd s0, s8, s0 / scvtf s1, w8
ENTER9, ENTER9_WORD = 0x1E8B38, 0x9400010D                                       # bl 0x1e8f6c  (action type 9)
ENTER17, ENTER17_WORD = 0x1E8BD4, 0x94000079                                     # bl 0x1e8db8  (action type 0x11)
ATTACH9, ATTACH17 = 0x1E8F6C, 0x1E8DB8
DISP, DISP_WORD, DBACK = 0x1E8A68, 0x39454688, 0x1E8A6C                          # ldrb w8, [x20, #0x151] (action type) / next instruction
WRAP, WRAP_WORD, WRAPBACK = 0x351B0C, 0xD102C3FF, 0x351B10                       # attach function entry: sub sp, sp, #0xb0 (every caller goes through it)
LOGPRINT = 0x5B7A40                                                              # PLT stub of __android_log_print
SEGMENTS = [(16, 63), (79, 47), (126, 51), (177, 36)]                            # ENTER_L, ENTER_R, EXIT_L, EXIT_R (vehicle_clips.json)
TOTAL = 213
CHECKS = {WRAP: WRAP_WORD, HOOK: HOOK_WORD, BACK: BACK_WORD, ENTER9: ENTER9_WORD, ENTER17: ENTER17_WORD, DISP: DISP_WORD}
LOG = os.environ.get('P3_VEH_LOG', '1') != '0'     # diagnostic lines tagged P3VEH in logcat (the game log file holds logcat); rate limited


WRAP_TEMPLATE = r'''
wrap:
    adrp  x16, #{spage}
    add   x16, x16, #{slo}
    str   x30, [x16]
    str   w2, [x16, #24]
    adrp  x9, #0x5cd000
    ldr   x9, [x9, #0xc98]
    ldr   x13, [x9, w1, sxtw #3]
    str   x13, [x16, #16]
    str   wzr, [x16, #8]
    cbz   x13, w_go
    str   xzr, [x16, #32]
    str   xzr, [x16, #40]
    str   xzr, [x16, #72]
    str   wzr, [x16, #44]
    ldr   x10, [x0, #0x18]
    ldr   w11, [x10, #0x2c]
    cmp   w11, #1
    b.lt  w_seatdone
    ldr   w12, [x10, #0x14]
    adrp  x14, #0x30ac000
    ldr   x14, [x14, #0x4e8]
    mov   w15, #0x54
    umaddl x14, w12, w15, x14
    add   x14, x14, #0x28
    mov   x17, x14
    add   w11, w11, #1
w_sl:
    ldurh w12, [x14, #-0x28]
    cmp   w2, w12
    b.eq  w_sf
    sub   w11, w11, #1
    add   x14, x14, #0x54
    cmp   w11, #1
    b.gt  w_sl
    b     w_seatdone
w_sf:
    ldr   s0, [x14, #0x1c]
    str   s0, [x16, #32]
    ldr   s0, [x14, #0x20]
    str   s0, [x16, #36]
    ldr   s0, [x14, #0x24]
    str   s0, [x16, #40]
    str   x14, [x16, #72]
    ldr   w11, [x10, #0x2c]
    mov   x12, x17
    movi  d1, #0
    mov   w15, w11
w_sum:
    ldr   s2, [x12, #0x20]
    fadd  s1, s1, s2
    add   x12, x12, #0x54
    subs  w15, w15, #1
    b.ne  w_sum
    scvtf s2, w11
    fdiv  s1, s1, s2
    ldr   s0, [x14, #0x20]
    fsub  s0, s0, s1
    str   s0, [x16, #44]
w_seatdone:
    ldr   x10, [x0, #0x18]
    ldrb  w11, [x10, #0x4a2]
    ldrb  w12, [x10, #0x4a0]
    orr   w11, w11, w12, lsl #8
    str   w11, [x16, #80]
    ldr   s0, [x13, #0x1cc]
    str   s0, [x16, #48]
    ldr   s0, [x13, #0x1d0]
    str   s0, [x16, #52]
    ldr   s0, [x13, #0x1d4]
    str   s0, [x16, #56]
    ldr   s0, [x0, #0x1cc]
    str   s0, [x16, #60]
    ldr   s0, [x0, #0x1d0]
    str   s0, [x16, #64]
    ldr   s0, [x0, #0x1d4]
    str   s0, [x16, #68]
    mov   w15, wzr
    adrp  x10, #0x2faf000
    ldrsw x10, [x10, #0x970]
    cmp   x10, #15
    b.hi  w_ck2
    adrp  x11, #0x2fb3000
    add   x11, x11, #0xb40
    add   x11, x11, x10, lsl #8
    ldrh  w12, [x11, #0xc2]
    mov   w14, #0xffff
    cmp   w12, w14
    b.ne  w_id
    ldrh  w12, [x11, #0xc0]
w_id:
    cmp   w12, #2048
    b.hs  w_ck2
    ldr   x12, [x9, x12, lsl #3]
    cmp   x12, x13
    cset  w12, eq
    orr   w15, w15, w12
w_ck2:
    ldr   x12, [x9]
    cmp   x12, x13
    cset  w12, eq
    orr   w15, w15, w12, lsl #1
    adrp  x11, #0x5cd000
    sub   x12, x30, x11
    mov   w10, #0xd000
    movk  w10, #0x5c, lsl #16
    add   x12, x12, x10
    mov   w10, #0x94b8
    movk  w10, #0x2b, lsl #16
    cmp   x12, x10
    cset  w11, eq
    orr   w15, w15, w11, lsl #2
    mov   w10, #0xac60
    movk  w10, #0x2b, lsl #16
    cmp   x12, x10
    cset  w11, eq
    orr   w15, w15, w11, lsl #2
    str   w15, [x16, #8]
w_go:
    adr   x30, post
    sub   sp, sp, #0xb0
    b     #{WRAPBACK}
post:
    adrp  x16, #{spage}
    add   x16, x16, #{slo}
    str   x0, [sp, #-16]!
    ldr   x9, [x16, #16]
    ldr   w14, [x16, #8]
    cbz   x9, post_done
    ldr   x10, [x9, #0x648]
{postlog}    cbz   w14, post_done
    cbz   x10, post_done
    bl    startanim
post_done:
    ldr   x0, [sp], #16
    adrp  x16, #{spage}
    add   x16, x16, #{slo}
    ldr   x30, [x16]
    ret
startanim:
    ldr   s0, [x16, #44]
    fcmp  s0, #0.0
    mov   w10, #1
    mov   w11, #2
    csel  w10, w11, w10, lt
    eor   x11, x9, x9, lsr #6
    ubfx  x11, x11, #4, #3
    adrp  x12, #{page}
    add   x12, x12, #{lo}
    add   x12, x12, x11, lsl #4
    mrs   x13, cntvct_el0
    str   x13, [x12]
    str   w10, [x12, #8]
    ret
'''


def enter_routine(name, attach):
    page, lo = STATE & ~0xFFF, STATE & 0xFFF
    spage, slo = SAVE & ~0xFFF, SAVE & 0xFFF
    log = ""
    if LOG:
        log = f"""    adrp  x9, #{spage}
    add   x9, x9, #{slo}
    ldr   s0, [x9, #32]
    mov   w5, #100
    scvtf s1, w5
    fmul  s0, s0, s1
    fcvtzs w3, s0
    adr   x0, fmt_{name}
    mov   x1, x19
    mov   x2, x20
    mov   w4, w21
    bl    logsub
"""
    return f"""
{name}:
    stp   x29, x30, [sp, #-48]!
    mov   x29, sp
    stp   x19, x20, [sp, #16]
    str   x21, [sp, #32]
    bl    #{attach}
    mov   w21, wzr
    ldr   x20, [x19, #0x648]
    cbz   x20, {name}_log
    adrp  x9, #{spage}
    add   x9, x9, #{slo}
    ldr   s0, [x9, #44]
    fcmp  s0, #0.0
    mov   w9, #1
    mov   w10, #2
    csel  w9, w10, w9, lt
    eor   x10, x19, x19, lsr #6
    ubfx  x10, x10, #4, #3
    adrp  x11, #{page}
    add   x11, x11, #{lo}
    add   x11, x11, x10, lsl #4
    mrs   x12, cntvct_el0
    str   x12, [x11]
    str   w9, [x11, #8]
    mov   w21, w9
{name}_log:
{log}    ldr   x21, [sp, #32]
    ldp   x19, x20, [sp, #16]
    ldp   x29, x30, [sp], #48
    ret
"""


def source():
    page, lo = STATE & ~0xFFF, STATE & 0xFFF
    cpage, clo = CNT & ~0xFFF, CNT & 0xFFF
    if LOG:
        sublog = f"""    stp   x14, x15, [sp, #-16]!
    adrp  x14, #{cpage}
    add   x14, x14, #{clo + 12}
    ldr   w15, [x14]
    cmp   w15, #60
    b.ge  h_nolog
    add   w15, w15, #1
    str   w15, [x14]
    str   x9, [sp, #-16]!
    mov   w14, #0x18
    udiv  x14, x9, x14
    adr   x0, fmt_sub
    mov   x1, x14
    mov   x2, x12
    mov   w3, w8
    bl    logsub
    ldr   x9, [sp], #16
h_nolog:
    ldp   x14, x15, [sp], #16
"""
    else:
        sublog = ""
    seg = '\n'.join('    .word %d, %d' % s for s in SEGMENTS)
    spage, slo = SAVE & ~0xFFF, SAVE & 0xFFF
    if LOG:
        postlog = f"""    adrp  x11, #{cpage}
    add   x11, x11, #{clo + 16}
    cbnz  w14, pl_pl
    ldr   w12, [x11]
    cmp   w12, #40
    b.ge  pl_skip
    add   w12, w12, #1
    str   w12, [x11]
    b     pl_do
pl_pl:
    ldr   w12, [x11, #4]
    cmp   w12, #100
    b.ge  pl_skip
    add   w12, w12, #1
    str   w12, [x11, #4]
pl_do:
    adrp  x11, #0x5cd000
    ldr   x12, [x16]
    sub   x12, x12, x11
    mov   w13, #0xd000
    movk  w13, #0x5c, lsl #16
    add   x12, x12, x13
    adr   x0, fmt_att
    mov   x1, x12
    mov   x2, x9
    cmp   x10, #0
    cset  w13, ne
    orr   w3, w14, w13, lsl #8
    ldr   w4, [x16, #24]
    ldr   s0, [x9, #0x650]
    mov   w5, #100
    scvtf s1, w5
    fmul  s0, s0, s1
    fcvtzs w5, s0
    bl    logsub
    mov   w5, #100
    scvtf s7, w5
    ldr   s0, [x16, #32]
    fmul  s0, s0, s7
    fcvtzs w1, s0
    ldr   s0, [x16, #36]
    fmul  s0, s0, s7
    fcvtzs w2, s0
    ldr   s0, [x16, #40]
    fmul  s0, s0, s7
    fcvtzs w3, s0
    ldr   w4, [x16, #24]
    adr   x0, fmt_seatrec
    bl    logsub
    ldr   s0, [x9, #0x650]
    fmul  s0, s0, s7
    fcvtzs w1, s0
    ldr   s0, [x9, #0x654]
    fmul  s0, s0, s7
    fcvtzs w2, s0
    ldr   s0, [x9, #0x658]
    fmul  s0, s0, s7
    fcvtzs w3, s0
    adr   x0, fmt_loc
    bl    logsub
    ldr   s0, [x16, #48]
    fmul  s0, s0, s7
    fcvtzs w1, s0
    ldr   s0, [x16, #52]
    fmul  s0, s0, s7
    fcvtzs w2, s0
    ldr   s0, [x16, #56]
    fmul  s0, s0, s7
    fcvtzs w3, s0
    adr   x0, fmt_pped
    bl    logsub
    ldr   s0, [x16, #60]
    fmul  s0, s0, s7
    fcvtzs w1, s0
    ldr   s0, [x16, #64]
    fmul  s0, s0, s7
    fcvtzs w2, s0
    ldr   s0, [x16, #68]
    fmul  s0, s0, s7
    fcvtzs w3, s0
    adr   x0, fmt_pveh
    bl    logsub
    ldr   x12, [x16, #72]
    sub   x12, x12, #0x28
    cbz   x12, pl_skip
    adr   x0, fmt_rec0
    ldr   w1, [x12, #0]
    ldr   w2, [x12, #4]
    ldr   w3, [x12, #8]
    ldr   w4, [x12, #12]
    ldr   w5, [x12, #16]
    bl    logsub
    adr   x0, fmt_rec1
    ldr   w1, [x12, #20]
    ldr   w2, [x12, #24]
    ldr   w3, [x12, #28]
    ldr   w4, [x12, #32]
    ldr   w5, [x12, #36]
    bl    logsub
    adr   x0, fmt_rec2
    ldr   w1, [x12, #40]
    ldr   w2, [x12, #44]
    ldr   w3, [x12, #48]
    ldr   w4, [x12, #52]
    ldr   w5, [x12, #56]
    bl    logsub
    adr   x0, fmt_rec3
    ldr   w1, [x12, #60]
    ldr   w2, [x12, #64]
    ldr   w3, [x12, #68]
    ldr   w4, [x12, #72]
    ldr   w5, [x12, #76]
    bl    logsub
    mov   w5, #1000
    scvtf s7, w5
    cbz   x10, pl_skip
    ldr   s0, [x10, #0x19c]
    fmul  s0, s0, s7
    fcvtzs w1, s0
    ldr   s0, [x10, #0x1a0]
    fmul  s0, s0, s7
    fcvtzs w2, s0
    ldr   s0, [x10, #0x1a4]
    fmul  s0, s0, s7
    fcvtzs w3, s0
    ldr   s0, [x10, #0x1ac]
    fmul  s0, s0, s7
    fcvtzs w4, s0
    ldr   s0, [x10, #0x1b0]
    fmul  s0, s0, s7
    fcvtzs w5, s0
    adr   x0, fmt_rows1
    bl    logsub
    ldr   s0, [x10, #0x1b4]
    fmul  s0, s0, s7
    fcvtzs w1, s0
    ldr   s0, [x10, #0x1bc]
    fmul  s0, s0, s7
    fcvtzs w2, s0
    ldr   s0, [x10, #0x1c0]
    fmul  s0, s0, s7
    fcvtzs w3, s0
    ldr   s0, [x10, #0x1c4]
    fmul  s0, s0, s7
    fcvtzs w4, s0
    adr   x0, fmt_rows2
    bl    logsub
    ldr   w1, [x16, #80]
    ldr   s0, [x16, #44]
    mov   w5, #100
    scvtf s1, w5
    fmul  s0, s0, s1
    fcvtzs w2, s0
    adr   x0, fmt_cls
    bl    logsub
pl_skip:
"""
    else:
        postlog = ""
    wrapcode = WRAP_TEMPLATE.format(spage=spage, slo=slo, page=page, lo=lo, WRAPBACK=WRAPBACK, postlog=postlog)
    if LOG:
        dlog = f"""
dlog:
    ldrb  w8, [x20, #0x151]
    cmp   w8, #9
    b.eq  dl_do
    cmp   w8, #17
    b.ne  dl_out
dl_do:
    adrp  x9, #{cpage}
    add   x9, x9, #{clo}
    ldr   w10, [x9]
    cmp   w10, #300
    b.ge  dl_out
    add   w10, w10, #1
    str   w10, [x9]
    str   x8, [sp, #-16]!
    adr   x0, fmt_act
    mov   x1, x8
    mov   x2, x19
    bl    logsub
    ldr   x8, [sp], #16
dl_out:
    b     #{DBACK}
"""
        logsub = f"""
logsub:
    sub   sp, sp, #0x110
    stp   x29, x30, [sp, #0xe0]
    add   x29, sp, #0xe0
    stp   x0, x1, [sp]
    stp   x2, x3, [sp, #16]
    stp   x4, x5, [sp, #32]
    stp   x6, x7, [sp, #48]
    stp   x8, x9, [sp, #64]
    stp   x10, x11, [sp, #80]
    stp   x12, x13, [sp, #96]
    stp   x14, x15, [sp, #112]
    stp   x16, x17, [sp, #128]
    stp   d0, d1, [sp, #144]
    stp   d2, d3, [sp, #160]
    stp   d4, d5, [sp, #176]
    stp   d6, d7, [sp, #192]
    mov   x7, x5
    mov   x6, x4
    mov   x5, x3
    mov   x4, x2
    mov   x3, x1
    mov   x2, x0
    adr   x1, tag
    mov   w0, #4
    bl    #{LOGPRINT}
    ldp   x0, x1, [sp]
    ldp   x2, x3, [sp, #16]
    ldp   x4, x5, [sp, #32]
    ldp   x6, x7, [sp, #48]
    ldp   x8, x9, [sp, #64]
    ldp   x10, x11, [sp, #80]
    ldp   x12, x13, [sp, #96]
    ldp   x14, x15, [sp, #112]
    ldp   x16, x17, [sp, #128]
    ldp   d0, d1, [sp, #144]
    ldp   d2, d3, [sp, #160]
    ldp   d4, d5, [sp, #176]
    ldp   d6, d7, [sp, #192]
    ldp   x29, x30, [sp, #0xe0]
    add   sp, sp, #0x110
    ret
"""
        hitlog = f"""
    adrp  x14, #{cpage}
    add   x14, x14, #{clo + 8}
    ldr   w15, [x14]
    add   w15, w15, #1
    str   w15, [x14]
    and   w9, w15, #0x7f
    cmp   w9, #1
    b.ne  nolog1
    mov   w9, #20000
    cmp   w15, w9
    b.ge  nolog1
    adr   x0, fmt_hit
    mov   x1, x8
    mov   x2, x12
    mov   w9, #1000
    scvtf s5, w9
    fmul  s5, s8, s5
    fcvtzs w3, s5
    bl    logsub
nolog1:
"""
        alog = f"""
    adrp  x9, #{cpage}
    add   x9, x9, #{clo + 4}
    ldr   w14, [x9]
    cmp   w14, #120
    b.ge  noalog
    add   w14, w14, #1
    str   w14, [x9]
    adr   x0, fmt_anim
    ldr   w1, [x13, #8]
    fcvtzs w2, s4
    mov   w3, w8
    bl    logsub
noalog:
"""
        strs = """
tag:
    .asciz "P3VEH"
fmt_act:
    .asciz "action type=%d ped=%llx"
fmt_enter9:
    .asciz "enter9 ped=%llx veh=%llx seatx=%d mode=%d"
fmt_enter17:
    .asciz "enter17 ped=%llx veh=%llx seatx=%d mode=%d"
fmt_hit:
    .asciz "builder clip10 F-1=%d mode=%d steer*1000=%d"
fmt_anim:
    .asciz "anim mode=%d frame=%d F-1=%d"
fmt_sub:
    .asciz "hook active: seat clip id %d mode %d F-1=%d"
fmt_seatrec:
    .asciz "seat record x100=%d y100=%d z100=%d seat=%d"
fmt_loc:
    .asciz "ped local pos after attach x100=%d y100=%d z100=%d"
fmt_pped:
    .asciz "before attach: ped pos x100=%d y100=%d z100=%d"
fmt_pveh:
    .asciz "before attach: vehicle pos x100=%d y100=%d z100=%d"
fmt_rec0:
    .asciz "seat record words [0..4] %x %x %x %x %x"
fmt_rec1:
    .asciz "seat record words [5..9] %x %x %x %x %x"
fmt_rec2:
    .asciz "seat record words [10..14] %x %x %x %x %x"
fmt_rec3:
    .asciz "seat record words [15..19] %x %x %x %x %x"
fmt_rows1:
    .asciz "vehicle matrix x1000 r0=%d %d %d r1=%d %d"
fmt_rows2:
    .asciz "vehicle matrix x1000 r1.z=%d r2=%d %d %d"
fmt_cls:
    .asciz "vehicle class bytes (a0<<8|a2)=%x lateral-mean x100=%d"
fmt_att:
    .asciz "attach caller=%llx ped=%llx flag=%x seat=%d x100=%d"
    .balign 16
"""
    else:
        dlog = f"""
dlog:
    ldrb  w8, [x20, #0x151]
    b     #{DBACK}
"""
        logsub = hitlog = alog = ""
        strs = """
    .balign 16
"""
    return f"""
hook:
    ldr   x9, [sp, #0x1e8]
    eor   x12, x9, x9, lsr #6
    ubfx  x12, x12, #4, #3
    adrp  x13, #{page}
    add   x13, x13, #{lo}
    add   x13, x13, x12, lsl #4
    ldr   w12, [x13, #8]
    cbz   w12, h_chk
    sub   x9, x20, x22
{sublog}    cmp   x9, #0xf0
    b.eq  h_chk
    cmp   x9, #0x2a0
    b.hi  h_chk
    cmp   x9, #0xf0
    b.lo  h_chk
    cmp   x9, #0x240
    b.eq  h_chk
    cmp   x9, #0x288
    b.eq  h_chk
    add   x20, x22, #0xf0
    ldr   w8, [x20, #4]
    sub   w8, w8, #1
    ldr   x10, [x20, #0x10]
h_chk:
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
    ubfx  x12, x12, #4, #3
    adrp  x13, #{page}
    add   x13, x13, #{lo}
    add   x13, x13, x12, lsl #4
    ldr   w12, [x13, #8]
{hitlog}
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
{alog}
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
{wrapcode}
{enter_routine('enter9', ATTACH9)}
{enter_routine('enter17', ATTACH17)}
{dlog}
{logsub}
{strs}
"""


def assemble(base):
    from keystone import Ks, KS_ARCH_ARM64, KS_MODE_LITTLE_ENDIAN
    ks = Ks(KS_ARCH_ARM64, KS_MODE_LITTLE_ENDIAN)
    src = source()
    enc, _ = ks.asm(src, base)
    code = bytes(enc)
    labels, pc = {}, base          # instructions are 4 bytes; .word lines hold n words; .asciz is len+1; .balign pads
    for line in src.strip().splitlines():
        t = line.strip()
        if not t: continue
        if t.endswith(':'): labels[t[:-1]] = pc; continue
        if t.startswith('.word'): pc += 4 * len(t[5:].split(','))
        elif t.startswith('.asciz'): pc += len(t[t.index('"') + 1:t.rindex('"')]) + 1
        elif t.startswith('.balign'):
            n = int(t.split()[1]); pc += -(pc - base) % n
        else: pc += 4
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
    assert len(code) % 16 == 0                 # the next patch appends to the cave and asserts 16-byte alignment (.balign 16 at the end of the source)
    d += code
    struct.pack_into('<QQ', d, PHDR_NOTE + 32, filesz + len(code), filesz + len(code))
    put(d, HOOK, b_(HOOK, L['hook']))
    put(d, ENTER9, bl_(ENTER9, L['enter9']))
    put(d, ENTER17, bl_(ENTER17, L['enter17']))
    put(d, DISP, b_(DISP, L['dlog']))
    put(d, WRAP, b_(WRAP, L['wrap']))
    print('patch_vehicle_anim: car enter animation (ENTER_L / ENTER_R, action types 9 and 0x11, player attach wrapper)%s, %d bytes of cave' % (', P3VEH logging' if LOG else '', len(code)))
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

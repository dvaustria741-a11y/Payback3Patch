#!/usr/bin/env python3
"""Patch libpayback3.so (arm64, v3.0.6 only): car ENTER animation (enter only; exit, NPC re-entry, walk to the door come later).

What the game does (read from the lib):
  * Entering: every route ends in the seat-attach function 0x351b0c (ped+0x648 = vehicle, ped+0x650.. = the seat vector, a vehicle-local position). The player's own
    routes are 0x2b8ea4 (caller 0x2b94b8) and 0x2ba068 (caller 0x2bac60); NPCs use the action handler 0x1e8a10 (types 9 / 0x11, calls at 0x1e8b38 / 0x1e8bd4).
    The attach is instant, the press happens from several metres away.
  * The seated pose of a vehicle is made in the anim builder (0x125254..0x12c4c4) from a seat clip: frame (steer + 0.5) * (frames - 1). The clip id comes from
    0x351aa8: the driver gets vehicle+0x4a2 itself (9 for the cop car), others default to 10. patch_anim.py extends clip 10 to 213 frames: the 16 stock steering
    frames, then ENTER_L / ENTER_R / EXIT_L / EXIT_R (tools/anim/make_vehicle.py). Those clips only hold the pose and the vertical root motion.
  * 0x285dd8(vehicle, door 0/1, out, 0) gives the world position of a door; the vehicle transform is at vehicle+0x78 (columns x, y, z, origin).
What this patch does:
  1. Wraps the attach function (entry 0x351b0c). It remembers the return address, the seat record (lateral position relative to the mean of the seats = which side),
     and whether the ped is the player. After the attach returns, for the player (and, via the type 9/0x11 hooks, NPCs) it starts a timer and, for the player, computes
     where the real door is relative to the seat (door record -> vehicle local) so the character can be moved from the door to the seat.
  2. Hook at 0x1257f8 in the anim builder: while an enter runs it replaces the vehicle's own seat clip (ids 9..28 except the bike clips) by the extended clip 10 and plays
     the ENTER segment by time (30 fps); the character's attach offset (ped+0x650/0x654) moves from the door to the seat along the clip's own horizontal progress
     profile (a table built by make_vehicle.py). When it ends the offset is put back and the stock steering frame is used again.
State is kept in the last 256 bytes of patch_menu's .bss zero page (the rest belongs to other patches). P3_VEH_ANIM=0 disables, P3_VEH_LOG=0 turns the P3VEH log lines off.
Needs the cave from patch_menu.py and `pip install keystone-engine` (the code is written as assembly below).
"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__))); from p3ver import A, F
import json, os, struct, sys, zipfile
import patch_menu as M
from patch_menu import b_, bl_, w, put

LIB = M.LIB
PHDR_NOTE = M.PHDR_NOTE
HERE = os.path.dirname(os.path.abspath(__file__))
CAVE = 0x5380000
ZP = A(0x537de58)                       # start of patch_menu's added zero page: radio 0x400.., camera 0x580, knife 0x600..0x700, helmet 0x700, wheel 0x768, trace 0x8a8..0xe00, health/minimap ..0xea8
STATE = ZP + 0xF00                      # 8 x 16 bytes (hashed by the character pointer): [0] u64 start counter, [8] u32 mode (0 none, 1 ENTER_L, 2 ENTER_R)
CNT = ZP + 0xF80                        # 8 x u32 log budgets: dispatcher, anim, builder hits, hook active, attach other, attach player, geometry, spare
SAVE = ZP + 0xFA0                       # 64 bytes: [0] caller lr, [8] player flag mask, [16] ped, [24] seat id, [32..44) seat vector, [44] seat lateral - mean, [48] seat record + 0x28, [56] class bytes
GEO = ZP + 0xFE0                        # 32 bytes (player only): [0] ped, [8] dx, [12] dy (door - seat, vehicle local), [16..28) base offset (the seat vector), [28] active
assert GEO + 32 - ZP <= M.MEMSZ_ADD, 'vehicle anim state outside the zero page'
HOOK, HOOK_WORD, BACK, BACK_WORD = 0x1257f8, 0x1E202900, 0x1257FC, 0x1E220101    # fadd s0, s8, s0 / scvtf s1, w8
ENTER9, ENTER9_WORD = 0x1E8B38, 0x9400010D                                       # bl 0x1e8f6c  (action type 9)
ENTER17, ENTER17_WORD = 0x1E8BD4, 0x94000079                                     # bl 0x1e8db8  (action type 0x11)
ATTACH9, ATTACH17 = 0x1E8F6C, 0x1E8DB8
DISP, DISP_WORD, DBACK = 0x1E8A68, 0x39454688, 0x1E8A6C                          # ldrb w8, [x20, #0x151] (action type) / next instruction
WRAP, WRAP_WORD, WRAPBACK = 0x351B0C, 0xD102C3FF, 0x351B10                       # attach function entry: sub sp, sp, #0xb0
DOORFN = 0x285DD8                                                                # world position of a door
LOGPRINT = 0x5B7A40                                                              # PLT stub of __android_log_print
SEGMENTS = [(16, 63), (79, 47), (126, 51), (177, 36)]                            # ENTER_L, ENTER_R, EXIT_L, EXIT_R (assets/vehicle/vehicle_clips.json)
TOTAL = 213
CHECKS = {WRAP: WRAP_WORD, HOOK: HOOK_WORD, BACK: BACK_WORD, ENTER9: ENTER9_WORD, ENTER17: ENTER17_WORD, DISP: DISP_WORD}
LOG = os.environ.get('P3_VEH_LOG', '1') != '0'     # diagnostic lines tagged P3VEH in logcat (the game log file holds logcat); rate limited


def pg(addr): return addr & ~0xFFF, addr & 0xFFF


def rtab():
    j = json.load(open(os.path.join(HERE, '..', 'assets', 'vehicle', 'vehicle_clips.json')))
    out = []
    for name, (base, count) in zip(('ENTER_L', 'ENTER_R'), SEGMENTS[:2]):
        seg = j['segments'][name]
        assert seg['base'] == base and seg['count'] == count == len(seg['profile_u8'])
        out += seg['profile_u8']
    return out


def w2l(off, rx, ry):
    """world point at sp+off -> vehicle local x, y (matrix at x3 = vehicle + 0x78, columns x y z, origin at +0x30); result in float registers rx, ry"""
    t = f"""    ldr   s0, [sp, #{off}]
    ldr   s1, [x3, #0x30]
    fsub  s0, s0, s1
    ldr   s1, [sp, #{off + 4}]
    ldr   s2, [x3, #0x34]
    fsub  s1, s1, s2
    ldr   s2, [sp, #{off + 8}]
    ldr   s3, [x3, #0x38]
    fsub  s2, s2, s3
"""
    for col, dst in ((0, rx), (0x10, ry)):
        t += f"""    ldr   s4, [x3, #{col}]
    ldr   s5, [x3, #{col + 4}]
    ldr   s6, [x3, #{col + 8}]
    fmul  s7, s0, s4
    fmadd s7, s1, s5, s7
    fmadd s7, s2, s6, s7
    fmul  s16, s4, s4
    fmadd s16, s5, s5, s16
    fmadd s16, s6, s6, s16
    fdiv  {dst}, s7, s16
"""
    return t


def sections():
    page, lo = pg(STATE)
    cpage, clo = pg(CNT)
    spage, slo = pg(SAVE)
    gpage, glo = pg(GEO)
    seg = '\n'.join('    .word %d, %d' % s for s in SEGMENTS)
    rbytes = '\n'.join('    .byte ' + ', '.join(str(x) for x in rtab()[i:i + 16]) for i in range(0, 110, 16))
    L = LOG

    # ---------------------------------------------------------------- log helpers (only when LOG)
    def cnt_gate(idx, limit, skip):
        return f"""    adrp  x11, #{cpage}
    add   x11, x11, #{clo + 4 * idx}
    ldr   w12, [x11]
    cmp   w12, #{limit}
    b.ge  {skip}
    add   w12, w12, #1
    str   w12, [x11]
"""

    # ---------------------------------------------------------------- builder hook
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
""" if L else ""
    hitlog = f"""    adrp  x14, #{cpage}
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
""" if L else ""
    alog = f"""    adrp  x9, #{cpage}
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
""" if L else ""

    hook = f"""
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
    cmp   x9, #0xd8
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
    sub   sp, sp, #80
    stp   x14, x15, [sp]
    stp   d4, d5, [sp, #16]
    stp   d6, d16, [sp, #32]
    stp   d17, d18, [sp, #48]
    str   x17, [sp, #64]
    ldr   x17, [sp, #{0x1E8 + 80}]
    eor   x12, x17, x17, lsr #6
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
    adrp  x14, #{gpage}
    add   x14, x14, #{glo}
    ldr   x9, [x14]
    cmp   x9, x17
    b.ne  geo_skip
    ldr   w9, [x14, #28]
    cbz   w9, geo_skip
    fcvtzs w9, s4
    cmp   w12, #16
    mov   w15, #63
    csel  w15, wzr, w15, eq
    add   w9, w9, w15
    adr   x15, rtab
    ldrb  w9, [x15, x9]
    ucvtf s16, w9
    mov   w15, #0x8081
    movk  w15, #0x3b80, lsl #16
    fmov  s17, w15
    fmul  s16, s16, s17
    ldr   s17, [x14, #8]
    ldr   s18, [x14, #16]
    fmadd s17, s17, s16, s18
    str   s17, [x17, #0x650]
    ldr   s17, [x14, #12]
    ldr   s18, [x14, #20]
    fmadd s17, s17, s16, s18
    str   s17, [x17, #0x654]
geo_skip:
    scvtf s6, w12
    fadd  s4, s4, s6
{alog}
    b     emit
finish:
    adrp  x14, #{gpage}
    add   x14, x14, #{glo}
    ldr   x9, [x14]
    cmp   x9, x17
    b.ne  fin_clr
    ldr   w9, [x14, #28]
    cbz   w9, fin_clr
    ldr   s17, [x14, #16]
    str   s17, [x17, #0x650]
    ldr   s17, [x14, #20]
    str   s17, [x17, #0x654]
    str   wzr, [x14, #28]
fin_clr:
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
    ldp   x14, x15, [sp]
    ldp   d4, d5, [sp, #16]
    ldp   d6, d16, [sp, #32]
    ldp   d17, d18, [sp, #48]
    ldr   x17, [sp, #64]
    add   sp, sp, #80
    b     t_back
stock:
    fadd  s0, s8, s0
    b     t_back
"""

    # ---------------------------------------------------------------- wrapper around the attach function
    postlog = ""
    if L:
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
    ldr   s0, [x16, #44]
    mov   w5, #100
    scvtf s1, w5
    fmul  s0, s0, s1
    fcvtzs w5, s0
    bl    logsub
    ldr   w1, [x16, #56]
    ldr   s0, [x16, #44]
    mov   w5, #100
    scvtf s1, w5
    fmul  s0, s0, s1
    fcvtzs w2, s0
    adr   x0, fmt_cls
    bl    logsub
pl_skip:
"""
    wrap = f"""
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
    str   xzr, [x16, #48]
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
    str   x14, [x16, #48]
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
    str   w11, [x16, #56]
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
    b     t_wrapback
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
    bl    geoinit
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
geoinit:
    sub   sp, sp, #0x70
    stp   x29, x30, [sp]
    stp   x19, x20, [sp, #16]
    stp   x21, x22, [sp, #32]
    stp   x14, x16, [sp, #48]
    stp   x9, x10, [sp, #64]
    mov   x19, x9
    mov   x20, x10
    adrp  x22, #{gpage}
    add   x22, x22, #{glo}
    str   wzr, [x22, #28]
    str   x19, [x22]
    ldr   s0, [x19, #0x650]
    str   s0, [x22, #16]
    ldr   s0, [x19, #0x654]
    str   s0, [x22, #20]
    ldr   s0, [x19, #0x658]
    str   s0, [x22, #24]
    mov   x0, x20
    mov   w1, #0
    add   x2, sp, #80
    mov   w3, #0
    bl    t_door
    mov   x0, x20
    mov   w1, #1
    add   x2, sp, #96
    mov   w3, #0
    bl    t_door
    add   x3, x20, #0x78
{w2l(80, 's18', 's19')}{w2l(96, 's20', 's21')}    ldr   s22, [x22, #20]
    fsub  s23, s19, s22
    fabs  s23, s23
    fsub  s24, s21, s22
    fabs  s24, s24
    fcmp  s23, s24
    fcsel s25, s18, s20, le
    fcsel s26, s19, s21, le
    ldr   s22, [x22, #16]
    fsub  s27, s25, s22
    ldr   s22, [x22, #20]
    fsub  s28, s26, s22
    mov   w5, #0x6666
    movk  w5, #0x3fa6, lsl #16
    fmov  s29, w5
    fmul  s27, s27, s29
    fmul  s28, s28, s29
    fmul  s30, s27, s27
    fmadd s30, s28, s28, s30
    mov   w5, #0xbc20
    movk  w5, #0x4bbe, lsl #16
    fmov  s29, w5
    fcmp  s30, s29
    b.mi  g_ok
    movi  d27, #0
    movi  d28, #0
g_ok:
    str   s27, [x22, #8]
    str   s28, [x22, #12]
    mov   w5, #1
    str   w5, [x22, #28]
""" + (f"""{cnt_gate(6, 40, 'g_nolog')}    fcvtzs w1, s18
    fcvtzs w2, s19
    fcvtzs w3, s20
    fcvtzs w4, s21
    ldr   s0, [x22, #20]
    fcvtzs w5, s0
    adr   x0, fmt_geo1
    bl    logsub
    ldr   s0, [x22, #16]
    fcvtzs w1, s0
    ldr   s0, [x22, #20]
    fcvtzs w2, s0
    ldr   s0, [x22, #24]
    fcvtzs w3, s0
    fcvtzs w4, s27
    fcvtzs w5, s28
    adr   x0, fmt_geo2
    bl    logsub
g_nolog:
""" if L else "") + """    ldp   x29, x30, [sp]
    ldp   x19, x20, [sp, #16]
    ldp   x21, x22, [sp, #32]
    ldp   x14, x16, [sp, #48]
    ldp   x9, x10, [sp, #64]
    add   sp, sp, #0x70
    ret
"""

    # ---------------------------------------------------------------- NPC routes (type 9 / 0x11 enter calls), action type log, log function
    def enter_routine(name, attach):
        lg = ""
        if L:
            lg = f"""    adrp  x9, #{spage}
    add   x9, x9, #{slo}
    ldr   s0, [x9, #44]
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
    bl    t_att_{name}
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
{lg}    ldr   x21, [sp, #32]
    ldp   x19, x20, [sp, #16]
    ldp   x29, x30, [sp], #48
    ret
"""

    if L:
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
    b     t_dback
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
    bl    t_log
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
        strs = """
tag:
    .asciz "P3VEH"
fmt_act:
    .asciz "action type=%d ped=%llx"
fmt_enter9:
    .asciz "enter9 ped=%llx veh=%llx lat100=%d mode=%d"
fmt_enter17:
    .asciz "enter17 ped=%llx veh=%llx lat100=%d mode=%d"
fmt_hit:
    .asciz "builder clip10 F-1=%d mode=%d steer*1000=%d"
fmt_anim:
    .asciz "anim mode=%d frame=%d F-1=%d"
fmt_sub:
    .asciz "hook active: seat clip id %d mode %d F-1=%d"
fmt_att:
    .asciz "attach caller=%llx ped=%llx flag=%x seat=%d lateral-mean x100=%d"
fmt_cls:
    .asciz "vehicle class bytes (a0<<8|a2)=%x lateral-mean x100=%d"
fmt_geo1:
    .asciz "door local xy: door0 %d %d door1 %d %d seat y %d"
fmt_geo2:
    .asciz "seat base %d %d %d, delta to door (x1.3) %d %d"
    .balign 16
"""
    else:
        dlog = f"""
dlog:
    ldrb  w8, [x20, #0x151]
    b     t_dback
"""
        logsub = ""
        strs = """
    .balign 16
"""
    tramps = f"""
t_door:
    b     #{DOORFN}
t_log:
    b     #{LOGPRINT}
t_att_enter9:
    b     #{ATTACH9}
t_att_enter17:
    b     #{ATTACH17}
t_wrapback:
    b     #{WRAPBACK}
t_back:
    b     #{BACK}
t_dback:
    b     #{DBACK}
"""
    data = f"""
segtab:
{seg}
rtab:
{rbytes}
    .balign 4
"""
    return tramps + hook + wrap + enter_routine('enter9', ATTACH9) + enter_routine('enter17', ATTACH17) + dlog + logsub + data + strs


def source():
    return sections()


def assemble(base):
    from keystone import Ks, KS_ARCH_ARM64, KS_MODE_LITTLE_ENDIAN
    ks = Ks(KS_ARCH_ARM64, KS_MODE_LITTLE_ENDIAN)
    src = source()
    enc, _ = ks.asm(src, base)
    code = bytes(enc)
    labels, pc = {}, base          # instructions are 4 bytes; .word n words; .byte n bytes; .asciz len+1; .balign pads
    for line in src.strip().splitlines():
        t = line.strip()
        if not t: continue
        if t.endswith(':'): labels[t[:-1]] = pc; continue
        if t.startswith('.word'): pc += 4 * len(t[5:].split(','))
        elif t.startswith('.byte'): pc += len(t[5:].split(','))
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
    print('patch_vehicle_anim: car enter animation (door geometry, driver clip 9, player attach wrapper)%s, %d bytes of cave' % (', P3VEH logging' if LOG else '', len(code)))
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

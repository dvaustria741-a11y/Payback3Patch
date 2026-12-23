.text
.global camera_btn_hook
.macro CALL off
    movz w17, #(\off & 0xffff)
    movk w17, #(\off >> 16), lsl #16
    add x17, x27, x17
    blr x17
.endm
camera_btn_hook:
    stp x29, x30, [sp, #-64]!
    mov x29, sp
    str x27, [sp, #16]
    adr x27, cfg_vaddr
    ldr w17, [x27]
    sub x27, x27, x17
    fmadd s10, s9, s14, s10
    ldr w8, [x26]
    cbz w8, 1f
    fmov s0, #-3.00000000
    fmov s1, #-5.00000000
    mov w2, w25
    mov w3, w24
    fmadd s0, s9, s0, s10
    fmadd s1, s9, s1, s15
    fcvtzs w0, s0
    fcvtzs w1, s1
    CALL 0x205728
    tst w0, #0xff
    b.eq 1f
    tst w23, #0xff
    b.eq 2f
    mov w0, #0x20
    mov w1, #0xac44
    CALL 0x1caa50
    movz w8, #0x3fd0
    movk w8, #0x427, lsl #16
    add x8, x27, x8
    ldr w9, [x8]
    add w9, w9, #1
    cmp w9, #3
    csel w9, wzr, w9, hs
    str w9, [x8]
2:
    str wzr, [x26]
1:
    add w8, w22, w22, lsl #1
    lsl w8, w8, #22
    orr w8, w8, #0xffffff
    str w8, [sp, #48]
    mov w0, #0x1ad
    CALL 0x24f6b4
    str s0, [sp, #32]
    mov w0, #0x1a4
    CALL 0x24f6b4
    ldr s1, [sp, #32]
    movz w8, #0xcccd
    movk w8, #0x3f4c, lsl #16
    fmov s2, w8
    fnmsub s0, s1, s2, s0
    fmov s1, #0.50000000
    fmadd s0, s0, s1, s10
    str s0, [sp, #36]
    ldr s3, [x28]
    fmov s2, #20.00000000
    fmadd s3, s3, s2, s15
    str s3, [sp, #40]
    mov w0, #0x1a4
    CALL 0x24f6d8
    ldr s3, [sp, #40]
    fmov s1, #-0.50000000
    fmadd s1, s0, s1, s3
    ldr s0, [sp, #36]
    ldr w1, [sp, #48]
    mov w0, #0x1a4
    CALL 0x24f004
    fmadd s10, s9, s14, s10
    ldr x27, [sp, #16]
    ldp x29, x30, [sp], #64
    ret
.macro FLAGADDR reg, tmp
    adr \reg, cfg_vaddr
    ldr w\tmp, [\reg]
    sub \reg, \reg, x\tmp
    movz x\tmp, #0xe3d8
    movk x\tmp, #0x537, lsl #16
    add \reg, \reg, x\tmp
.endm
.balign 16
sel_foot:
    ldr w8, [x8, #0x114]
    FLAGADDR x10, 11
    strb wzr, [x10]
sel_foot_tail:
    b sel_foot_tail
.balign 16
sel_veh:
    ldr w8, [x8, #0x110]
    FLAGADDR x10, 11
    mov w12, #1
    strb w12, [x10]
sel_veh_tail:
    b sel_veh_tail
.balign 16
sel_pick:
    mov x13, x8
    ldr w8, [x8]
    FLAGADDR x10, 11
    ubfx w12, w13, #2, #1
    eor w12, w12, #1
    strb w12, [x10]
sel_pick_tail:
    b sel_pick_tail
.balign 16
foot_hook:
    stp x29, x30, [sp, #-64]!
    mov x29, sp
    str x27, [sp, #16]
    str w1, [sp, #24]
    str s0, [sp, #28]
    str s1, [sp, #32]
    adr x27, cfg_vaddr
    ldr w17, [x27]
    sub x27, x27, x17
    CALL 0x24f004
common:
    movz x8, #0xe3d8
    movk x8, #0x537, lsl #16
    add x8, x27, x8
    ldrb w9, [x8]
    cbz w9, 1f
    strb wzr, [x8, #0x40]
    b 9f
1:
    mov w0, #0x1a2
    CALL 0x24f6b4
    str s0, [sp, #36]
    fmov s1, #4.75000000
    ldr s2, [sp, #28]
    fmadd s2, s0, s1, s2
    str s2, [sp, #40]
    mov w0, #0x1a2
    CALL 0x24f6d8
    str s0, [sp, #44]
    movz x8, #0xc870
    movk x8, #0x5c, lsl #16
    add x8, x27, x8
    ldr x8, [x8]
    ldr w9, [x8]
    cbz w9, 3f
    ldr s0, [sp, #40]
    ldr s1, [sp, #32]
    ldr s2, [sp, #36]
    ldr s3, [sp, #44]
    fcvtzs w0, s0
    fcvtzs w1, s1
    fcvtzs w2, s2
    fcvtzs w3, s3
    CALL 0x205728
    tst w0, #0xff
    b.eq 3f
    mov w0, #0x20
    mov w1, #0xac44
    CALL 0x1caa50
    movz w8, #0x3fd4
    movk w8, #0x427, lsl #16
    add x8, x27, x8
    ldr w9, [x8]
    cmp w9, #0
    cset w9, eq
    str w9, [x8]
    movz x8, #0xc870
    movk x8, #0x5c, lsl #16
    add x8, x27, x8
    ldr x8, [x8]
    str wzr, [x8]
3:
    ldr w1, [sp, #24]
    ldr s0, [sp, #40]
    ldr s1, [sp, #32]
    mov w0, #0x1a4
    CALL 0x24f004
    // ---- Scope is only shown while the local ped holds a gun (same weapon test as aim_hook); otherwise aim is cleared and nothing is drawn ----
    movz x16, #0xeb70
    movk x16, #0x2fa, lsl #16
    ldrsw x8, [x27, x16]
    movz x16, #0x2d40
    movk x16, #0x2fb, lsl #16
    add x10, x27, x16
    add x10, x10, x8, lsl #8
    ldrh w11, [x10, #0xc2]
    mov w8, #0xffff
    cmp w11, w8
    b.ne 5f
    ldrh w11, [x10, #0xc0]
5:
    tbnz w11, #15, 6f
    movz x16, #0xed38
    movk x16, #0x2fa, lsl #16
    add x16, x27, x16
    ldr x8, [x16, x11, lsl #3]
    cbz x8, 6f
    ldr w8, [x8, #1540]
    cbz w8, 6f
    cmp w8, #0x3
    b.eq 6f
    cmp w8, #0xe
    b.eq 6f
    cmp w8, #0x14
    b.eq 6f
    cmp w8, #0x64
    b.ne 7f
6:
    movz x8, #0xe480
    movk x8, #0x537, lsl #16
    add x8, x27, x8
    str wzr, [x8]                // Scope hidden for the HUD image layer
    movz x8, #0xe418
    movk x8, #0x537, lsl #16
    add x8, x27, x8
    strb wzr, [x8]
    b 9f
7:
    // ---- Scope button: right of the camera button, own glyph 0x2a2 (stock Shoot crosshair rect, see patch_glyphs.py) ----
    mov w0, #0x2a2
    CALL 0x24f6b4
    str s0, [sp, #48]
    mov w0, #0x2a2
    CALL 0x24f6d8
    str s0, [sp, #52]
    ldr s1, [sp, #36]
    fmov s2, #1.75000000
    ldr s0, [sp, #40]
    fmadd s0, s1, s2, s0
    ldr s3, [sp, #48]
    fmov s4, #-0.50000000
    fmadd s0, s3, s4, s0
    str s0, [sp, #56]
    ldr s1, [sp, #44]
    ldr s2, [sp, #32]
    fmov s5, #0.50000000
    fmadd s2, s1, s5, s2
    ldr s3, [sp, #52]
    fmadd s2, s3, s4, s2
    str s2, [sp, #60]
    movz x8, #0xc870
    movk x8, #0x5c, lsl #16
    add x8, x27, x8
    ldr x8, [x8]
    ldr w9, [x8]
    cbz w9, 4f
    ldr s0, [sp, #56]
    ldr s1, [sp, #60]
    ldr s2, [sp, #48]
    ldr s3, [sp, #52]
    fcvtzs w0, s0
    fcvtzs w1, s1
    fcvtzs w2, s2
    fcvtzs w3, s3
    CALL 0x205728
    tst w0, #0xff
    b.eq 4f
    mov w0, #0x20
    mov w1, #0xac44
    CALL 0x1caa50
    movz x8, #0xe418
    movk x8, #0x537, lsl #16
    add x8, x27, x8
    ldrb w9, [x8]
    eor w9, w9, #1
    strb w9, [x8]
    movz x8, #0xc870
    movk x8, #0x5c, lsl #16
    add x8, x27, x8
    ldr x8, [x8]
    str wzr, [x8]
4:
    // The icon is drawn by the HUD image system (tools/hud/hud.c, layer "scope"): publish state (1 shown, 2 shown and on), box x, y, w, h.
    movz x8, #0xe480
    movk x8, #0x537, lsl #16
    add x8, x27, x8
    ldr s0, [sp, #56]
    ldr s1, [sp, #60]
    ldr s2, [sp, #48]
    ldr s3, [sp, #52]
    stp s0, s1, [x8, #4]
    stp s2, s3, [x8, #12]
    movz x9, #0xe418
    movk x9, #0x537, lsl #16
    add x9, x27, x9
    ldrb w10, [x9]
    mov w11, #1
    mov w12, #2
    cmp w10, #0
    csel w11, w12, w11, ne
    str w11, [x8]
9:
    ldr x27, [sp, #16]
    ldp x29, x30, [sp], #64
    ret
.balign 16
foot_hook2:
    stp x29, x30, [sp, #-64]!
    mov x29, sp
    str x27, [sp, #16]
    str w1, [sp, #24]
    str s0, [sp, #28]
    str s1, [sp, #32]
    adr x27, cfg_vaddr
    ldr w17, [x27]
    sub x27, x27, x17
    CALL 0x24b4a4
    b common
.balign 16
aim_hook:
    // replaces `ldrb w8, [sp, #104]` at 0x2d8264 (player update, once per ped; x20 = globals page, [x20+2752] = ped being updated): w8 = this frame's
    // "fire" byte. For the local player with Scope on it becomes 1 and the player's slot in the fire table is marked 2 (real input writes 1),
    // so the game runs its whole held-Shoot path (aim, camera, aim drag, facing). fire_hook then drops the shot.
    ldrb w8, [sp, #104]
    stp x29, x30, [sp, #-128]!
    mov x29, sp
    stp x0, x1, [sp, #16]
    stp x2, x3, [sp, #32]
    stp x9, x10, [sp, #48]
    stp x11, x12, [sp, #64]
    stp x13, x16, [sp, #80]
    str x17, [sp, #96]
    str x8, [sp, #104]
    stp x19, x21, [sp, #112]
    adr x17, cfg_vaddr
    ldr w16, [x17]
    sub x17, x17, x16
    movz x16, #0xe4a0            // debug area: [0] last decision, [1] weapon id, [2] pass counter (the Scope icon colour shows [0], see hud.c)
    movk x16, #0x537, lsl #16
    add x21, x17, x16
    ldrb w0, [x21]
    cbnz w0, 1f
    mov w0, #1                   // 1 = entered, no local pass yet
    strb w0, [x21]
1:
    ldr x19, [x20, #2752]         // ped being updated
    movz x16, #0xeb70            // index of the local player, as the game reads it at 0x2d826c
    movk x16, #0x2fa, lsl #16
    ldr w0, [x17, x16]
    movz x16, #0x13d8
    movk x16, #0x30, lsl #16
    add x16, x17, x16
    blr x16                      // 0x3013d8(index) = local player's ped
    cmp x0, x19
    b.ne 9f                      // another ped
    adr x17, cfg_vaddr           // the call may have used x17
    ldr w16, [x17]
    sub x17, x17, x16
    ldr w0, [x19, #1540]
    strb w0, [x21, #1]
    ldrb w0, [x21, #2]
    add w0, w0, #1
    strb w0, [x21, #2]
    movz x16, #0xe458
    movk x16, #0x537, lsl #16
    add x11, x17, x16            // &injected
    str xzr, [x11]
    ldrsb x12, [x19, #2102]       // player slot
    tbnz w12, #31, 9f
    ldr x0, [x19, #24]
    ldrb w0, [x0, #65]           // the game's own choice of fire table (see the stores at 0x2e3798 / 0x2e37ac)
    movz x16, #0xff18
    movk x16, #0x2ff, lsl #16
    cbz w0, 3f
    movz x16, #0xa9e8
    movk x16, #0x300, lsl #16
3:
    add x10, x17, x16
    add x10, x10, x12            // &fire[slot]
    ldr x8, [sp, #104]
    cbnz w8, 71f                 // real Shoot held: shoot normally
    movz x16, #0xe418
    movk x16, #0x537, lsl #16
    ldrb w0, [x17, x16]
    cbz w0, 72f
    movz x16, #0xe3d8
    movk x16, #0x537, lsl #16
    ldrb w0, [x17, x16]
    cbnz w0, 73f
    ldr w0, [x19, #1540]          // weapon: not unarmed, not 3, 0xe, 0x14, knife 0x64
    cbz w0, 74f
    cmp w0, #0x3
    b.eq 74f
    cmp w0, #0xe
    b.eq 74f
    cmp w0, #0x14
    b.eq 74f
    cmp w0, #0x64
    b.eq 74f
    mov w0, #2
    strb w0, [x10]
    str x19, [x11]
    strb w12, [x11, #8]          // player slot, for the clear thunks
    mov w8, #1
    str x8, [sp, #104]
    strb w8, [x29, #232]         // the caller's own fire byte ([sp,#104] there): the weapon update reads it again later as its fire argument
    mov w0, #7
    b 75f
71:
    mov w0, #3
    b 75f
72:
    mov w0, #4
    b 75f
73:
    mov w0, #5
    b 75f
74:
    mov w0, #6
75:
    strb w0, [x21]
9:
    ldr x8, [sp, #104]
    ldr x17, [sp, #96]
    ldp x13, x16, [sp, #80]
    ldp x11, x12, [sp, #64]
    ldp x9, x10, [sp, #48]
    ldp x2, x3, [sp, #32]
    ldp x0, x1, [sp, #16]
    ldp x19, x21, [sp, #112]
    ldp x29, x30, [sp], #128
    ret
.balign 16
fire_hook:
    // replaces `strb w8, [x19, #1500]` at 0x2cbaa0 (weapon update, x19 = ped, w25 = fire). The shot timer is already reset as for a real shot;
    // for the injected ped, clear w25 so no bullet, ammo use or shot sound follows. x9 and x10 are live in the caller.
    strb w8, [x19, #1500]
    adr x17, cfg_vaddr
    ldr w16, [x17]
    sub x17, x17, x16
    movz x16, #0xe458
    movk x16, #0x537, lsl #16
    ldr x16, [x17, x16]
    cmp x16, x19
    b.ne 9f
    mov w25, wzr
9:
    ret
.balign 16
.macro CLEAR_THUNK name, base, idx, idxw
.balign 16
\name:
    // replaces a `strb wzr, [base, idx]` that writes "Shoot not held" into the fire table. Does that write, then re-applies Scope's mark for the injected player,
    // so the HUD and the player update cannot erase it before the camera and aim-drag code read it.
    strb wzr, [\base, \idx]
    stp x16, x17, [sp, #-32]!
    str x15, [sp, #16]
    mrs x15, nzcv
    adr x17, cfg_vaddr
    ldr w16, [x17]
    sub x17, x17, x16
    movz x16, #0xe458
    movk x16, #0x537, lsl #16
    add x17, x17, x16
    ldr x16, [x17]
    cbz x16, 9f
    ldrb w16, [x17, #8]
    cmp w16, \idxw
    b.ne 9f
    mov w16, #2
    strb w16, [\base, \idx]
9:
    msr nzcv, x15
    ldr x15, [sp, #16]
    ldp x16, x17, [sp], #32
    ret
.endm
CLEAR_THUNK clr_hud, x8, x25, w25
CLEAR_THUNK clr_ped, x11, x8, w8
.balign 16
clr_hud2:
    sxtw x15, w25
    strb wzr, [x9, x15]
    stp x16, x17, [sp, #-32]!
    str x15, [sp, #16]
    mrs x15, nzcv
    adr x17, cfg_vaddr
    ldr w16, [x17]
    sub x17, x17, x16
    movz x16, #0xe458
    movk x16, #0x537, lsl #16
    add x17, x17, x16
    ldr x16, [x17]
    cbz x16, 9f
    ldrb w16, [x17, #8]
    cmp w16, w25
    b.ne 9f
    mov w16, #2
    sxtw x17, w25
    strb w16, [x9, x17]
9:
    msr nzcv, x15
    ldr x15, [sp, #16]
    ldp x16, x17, [sp], #32
    ret
.balign 16
cfg_vaddr:
    .word 0
    .word 0
    .word 0
    .word 0

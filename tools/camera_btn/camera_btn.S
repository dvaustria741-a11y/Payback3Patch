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
    CALL 0x203ae0
    tst w0, #0xff
    b.eq 1f
    tst w23, #0xff
    b.eq 2f
    mov w0, #0x20
    mov w1, #0xac44
    CALL 0x1c91e0
    movz w8, #0x2010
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
    CALL 0x24da1c
    str s0, [sp, #32]
    mov w0, #0x1a4
    CALL 0x24da1c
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
    CALL 0x24da40
    ldr s3, [sp, #40]
    fmov s1, #-0.50000000
    fmadd s1, s0, s1, s3
    ldr s0, [sp, #36]
    ldr w1, [sp, #48]
    mov w0, #0x1a4
    CALL 0x24d374
    fmadd s10, s9, s14, s10
    ldr x27, [sp, #16]
    ldp x29, x30, [sp], #64
    ret
.macro FLAGADDR reg, tmp
    adr \reg, cfg_vaddr
    ldr w\tmp, [\reg]
    sub \reg, \reg, x\tmp
    movz x\tmp, #0xc458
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
    CALL 0x24d374
common:
    movz x8, #0xc458
    movk x8, #0x537, lsl #16
    add x8, x27, x8
    ldrb w9, [x8]
    cbz w9, 1f
    strb wzr, [x8, #0x40]
    b 9f
1:
    bl probe_step
    mov w0, #0x1a2
    CALL 0x24da1c
    str s0, [sp, #36]
    fmov s1, #4.75000000
    ldr s2, [sp, #28]
    fmadd s2, s0, s1, s2
    str s2, [sp, #40]
    mov w0, #0x1a2
    CALL 0x24da40
    str s0, [sp, #44]
    movz x8, #0xa9e0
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
    CALL 0x203ae0
    tst w0, #0xff
    b.eq 3f
    mov w0, #0x20
    mov w1, #0xac44
    CALL 0x1c91e0
    movz w8, #0x2014
    movk w8, #0x427, lsl #16
    add x8, x27, x8
    ldr w9, [x8]
    cmp w9, #0
    cset w9, eq
    str w9, [x8]
    movz x8, #0xa9e0
    movk x8, #0x5c, lsl #16
    add x8, x27, x8
    ldr x8, [x8]
    str wzr, [x8]
3:
    ldr w1, [sp, #24]
    ldr s0, [sp, #40]
    ldr s1, [sp, #32]
    mov w0, #0x1a4
    CALL 0x24d374
    // ---- Scope button: right of the camera button, own glyph 0x2a2 (stock Shoot crosshair rect, see patch_glyphs.py) ----
    mov w0, #0x2a2
    CALL 0x24da1c
    str s0, [sp, #48]
    mov w0, #0x2a2
    CALL 0x24da40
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
    movz x8, #0xa9e0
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
    CALL 0x203ae0
    tst w0, #0xff
    b.eq 4f
    mov w0, #0x20
    mov w1, #0xac44
    CALL 0x1c91e0
    bl probe_start
    movz x8, #0xa9e0
    movk x8, #0x5c, lsl #16
    add x8, x27, x8
    ldr x8, [x8]
    str wzr, [x8]
4:
    ldr w1, [sp, #24]
    ldr s0, [sp, #56]
    ldr s1, [sp, #60]
    mov w0, #0x2a2
    CALL 0x24d374
    movz x8, #0xc4dc
    movk x8, #0x537, lsl #16
    add x8, x27, x8
    ldr w9, [x8]
    cmp w9, #2
    b.ne 9f
    ldr w1, [sp, #24]
    ldr s0, [sp, #56]
    ldr s1, [sp, #60]
    mov w0, #0x2a2
    CALL 0x24d374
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
    CALL 0x24983c
    b common
.balign 16
scope_proj:
    // entry of the perspective projection builder 0x17c2c0: s0 = FOV (degrees), s1 = aspect, s2 = near, s3 = far
    // scene calls use near ~0.005, HUD calls use near 10, so only scene calls are zoomed. x16/x17 are free scratch at function entry.
    adr x17, cfg_vaddr
    ldr w16, [x17]
    sub x17, x17, x16
    movz x16, #0xc498
    movk x16, #0x537, lsl #16
    add x16, x17, x16
    ldrb w16, [x16]
    cbz w16, 1f
    movz w16, #0xd70a
    movk w16, #0x3c23, lsl #16
    fmov s17, w16
    fcmp s2, s17
    b.ge 1f
    fmov s16, #0.50000000
    fmul s0, s0, s16
1:
    str d10, [sp, #-0x30]!
scope_proj_tail:
    b scope_proj_tail
.macro PSTATE reg
    movz \reg, #0xc4d8
    movk \reg, #0x537, lsl #16
    add \reg, x27, \reg
.endm
.macro LIBADDR reg, va
    movz \reg, #(\va & 0xffff)
    movk \reg, #(\va >> 16), lsl #16
    add \reg, x27, \reg
.endm
.macro DUMP va, len
    LIBADDR x0, \va
    mov x1, #\len
    mov x2, #1
    mov x3, x20
    CALL 0x5b3c30
.endm
.balign 16
probe_start:
    stp x29, x30, [sp, #-48]!
    mov x29, sp
    stp x19, x21, [sp, #16]
    PSTATE x19
    ldr w8, [x19, #4]
    cbnz w8, 9f
    mov w21, wzr
    adr x0, path_dl
    adr x1, str_wb
    CALL 0x5b39b0
    cbnz x0, 8f
    mov w21, #1
    adr x0, path_ext
    adr x1, str_wb
    CALL 0x5b39b0
    cbnz x0, 8f
    mov w21, #2
    adr x0, probe_name
    mov w1, #3
    CALL 0x1150e8
    cbz x0, 9f
8:
    str w21, [x19, #16]
    str x0, [x19, #8]
    str xzr, [x19, #24]
    str wzr, [x19, #32]
    str wzr, [x19]
    mov w8, #1
    str w8, [x19, #4]
9:
    ldp x19, x21, [sp, #16]
    ldp x29, x30, [sp], #48
    ret
.balign 16
probe_cue:
    stp x29, x30, [sp, #-16]!
    mov x29, sp
    mov w0, #0x20
    mov w1, #0xac44
    CALL 0x1c91e0
    ldp x29, x30, [sp], #16
    ret
// probe_sample(w0 = kind: 0 released, 1 holding Shoot): writes one sample to P3Probe.bin
//   header 32 bytes: u32 'PRB3', u32 kind, u32 seq, u32 ped-present, u64 player record ptr, u64 ped ptr
//   then 0x100 bytes of the player record, 0x1800 bytes of the ped (only if present), 0x100 bytes at 0x2facc00, 0x400 at 0x2fb0e00, 0x400 at 0x4490e00, 0x200 at 0x304e200
// The record and ped are found exactly like the game's camera mode selector 0x26a02c does it.
.balign 16
probe_sample:
    stp x29, x30, [sp, #-96]!
    mov x29, sp
    stp x19, x20, [sp, #16]
    stp x21, x22, [sp, #32]
    str w0, [sp, #52]
    PSTATE x19
    ldr x20, [x19, #8]
    LIBADDR x8, 0x2facc70
    ldrsw x8, [x8]
    LIBADDR x9, 0x2fb0e40
    add x21, x9, x8, lsl #8
    ldrh w10, [x21, #0xc2]
    mov w11, #0xffff
    cmp w10, w11
    b.ne 1f
    ldrh w10, [x21, #0xc0]
1:
    sxth x10, w10
    LIBADDR x9, 0x2face38
    ldr x22, [x9, x10, lsl #3]
    movz w8, #0x5250
    movk w8, #0x3342, lsl #16
    str w8, [sp, #48]
    ldr w8, [x19, #32]
    str w8, [sp, #56]
    cmp x22, #0
    cset w8, ne
    str w8, [sp, #60]
    str x21, [sp, #64]
    str x22, [sp, #72]
    add x0, sp, #48
    mov x1, #32
    mov x2, #1
    mov x3, x20
    CALL 0x5b3c30
    mov x0, x21
    mov x1, #0x100
    mov x2, #1
    mov x3, x20
    CALL 0x5b3c30
    cbz x22, 2f
    mov x0, x22
    mov x1, #0x1800
    mov x2, #1
    mov x3, x20
    CALL 0x5b3c30
2:
    DUMP 0x2facc00, 0x100
    DUMP 0x2fb0e00, 0x400
    DUMP 0x4490e00, 0x400
    DUMP 0x304e200, 0x200
    ldp x21, x22, [sp, #32]
    ldp x19, x20, [sp, #16]
    ldp x29, x30, [sp], #96
    ret
// probe_step: runs every frame while on foot. 180 frames idle -> sample (released) + click, Scope bright = HOLD Shoot;
// 300 frames -> sample (holding) + click, Scope normal = RELEASE; 300 frames -> sample (released) + click; repeats for 4 cycles, then the file is closed.
.balign 16
probe_step:
    stp x29, x30, [sp, #-48]!
    mov x29, sp
    stp x19, x20, [sp, #16]
    PSTATE x19
    ldr w8, [x19, #4]
    cbz w8, 9f
    ldr w9, [x19]
    add w9, w9, #1
    str w9, [x19]
    cmp w8, #1
    b.ne 2f
    cmp w9, #180
    b.lo 9f
    mov w0, #0
    bl probe_sample
    bl probe_cue
    str wzr, [x19]
    mov w8, #2
    str w8, [x19, #4]
    b 9f
2:
    cmp w9, #300
    b.lo 9f
    cmp w8, #2
    b.ne 3f
    mov w0, #1
    bl probe_sample
    bl probe_cue
    str wzr, [x19]
    mov w8, #3
    str w8, [x19, #4]
    b 9f
3:
    mov w0, #0
    bl probe_sample
    bl probe_cue
    str wzr, [x19]
    ldr w10, [x19, #32]
    add w10, w10, #1
    str w10, [x19, #32]
    cmp w10, #4
    b.hs 4f
    mov w8, #2
    str w8, [x19, #4]
    b 9f
4:
    ldr x0, [x19, #8]
    CALL 0x115438
    str wzr, [x19, #4]
9:
    ldp x19, x20, [sp, #16]
    ldp x29, x30, [sp], #48
    ret
probe_name:
    .asciz "P3Probe.bin"
str_wb:
    .asciz "wb"
path_dl:
    .asciz "/storage/emulated/0/Download/P3Probe.bin"
path_ext:
    .asciz "/storage/emulated/0/Android/data/net.apex_designs.pb3/files/P3Probe.bin"
.balign 16
cfg_vaddr:
    .word 0
    .word 0
    .word 0
    .word 0

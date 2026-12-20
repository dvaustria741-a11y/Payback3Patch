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
.balign 16
cfg_vaddr:
    .word 0
    .word 0
    .word 0
    .word 0

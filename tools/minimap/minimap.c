/* GTA 6 style minimap shape, Payback 3 v3.0.5 arm64 (scripts/patch_minimap.py).
 * The stock minimap is a 64 segment triangle fan: the HUD function calls sincosf(angle, &x, &y) for every rim point and draws
 * centre + R * (x, y). Both calls in that loop are redirected to hook_fan, which returns the point of a ROUNDED RECTANGLE for the same
 * angle (as a fraction of R), so the fan, and with it everything the game draws inside it, gets the new shape with no other change.
 * The "N" badge (glyph 0x169) is placed with the same sincosf call: hook_n pins it to the top-right corner of the rectangle.
 * hook_rad shrinks the radius the map icons are clamped to, so the icons stay inside the rectangle. Units: fraction of the old radius R. */
typedef unsigned int u32; typedef unsigned long u64;
const volatile u32 cfg_vaddr = 0;
#define SINCOS 0x5b5c00ul   /* the game's sincosf(float, float* sin, float* cos) */
#define KX 0.92f            /* half width  */
#define KY 0.80f            /* half height */
#define KR 0.28f            /* corner radius */
typedef void (*sc_t)(float, float*, float*);

static inline u64 base(void) { u64 p; __asm__("adr %0, cfg_vaddr" : "=r"(p)); return p - cfg_vaddr; }

void __attribute__((section(".text.first"), used)) hook_fan(float th, float* ox, float* oy) {
    float s, c; ((sc_t)(base() + SINCOS))(th, &s, &c);
    *ox = (s < 0 ? -(KX - KR) : (KX - KR)) + KR * s;   /* corner centre of the quadrant + KR * unit direction */
    *oy = (c < 0 ? -(KY - KR) : (KY - KR)) + KR * c;
}
void __attribute__((used)) hook_n(float th, float* ox, float* oy) {   /* top-right corner: +x right, -y up (screen y grows down) */
    (void)th;
    *ox = (KX - KR) + KR * 0.70710678f; *oy = -((KY - KR) + KR * 0.70710678f);
}
/* replaces `str s1, [sp, #0x80]` (the icon clamp radius): s1 *= 0.8125 (about KY) first. Only s30 is touched (saved here). */
__asm__(".text\n.global hook_rad\nhook_rad:\n"
        "  str q30, [sp, #-16]!\n  fmov s30, #0.81250000\n  fmul s1, s1, s30\n  ldr q30, [sp], #16\n  str s1, [sp, #0x80]\n  ret\n");

/* ---- TILT (perspective) ----------------------------------------------------------------------------------------------------------
 * The roads / lines are screen points computed in the point loop of 0x455878 (called from the map draw 0x454fd0). Every point P = (x, y) is
 * moved by a plane perspective around the minimap centre C = (cx, cy) = [x22], [x22+4] (x22 = the draw struct, live in that loop):
 *     d = P - C;  f = TILT_K / (TILT_A + 1 - (TILT_A / (0.8 R)) * d.y);  P' = C + f * d      (screen y grows down: far = top = smaller f)
 * with TILT_A = 1.0 (was 0.5: too weak to notice), TILT_K = 1 + 2 * TILT_A = 3.0, so the top edge of the window (d.y = -0.8 R) has scale 1.0 (no gap at the top), the bottom is
 * zoomed up (see test_minimap.py, it prints the table). The centre (player arrow) does not move.
 * R = the minimap radius (s2 of 0x454fd0), saved by entry_hook together with the caller's return address (MM); the warp only runs when the caller is
 * inside the HUD function 0x1fe300..0x205800, so any other user of 0x454fd0 is untouched.
 * Sites: hook_pt_a replaces `str d2, [sp, #0x58]` (normal path, point in v2), hook_pt_b replaces `tst w0, #0xff` (clipped path: the point is already at
 * [sp, #0x58]; flags are set at the end exactly like the original). Only x30, v2 and the flags change; q16-q22 and x15-x17 are saved. */
#define MMADDR 0x537ecc0ul   /* f32 R, pad, u64 caller lr: free bss words between the Health state (0x537ec58, 32 bytes), ending before 0x537ed00 */
__asm__(".text\n"
".macro TILT mode, L\n"
"  sub sp, sp, #0xa0\n"
"  stp q16, q17, [sp]\n  stp q18, q19, [sp, #0x20]\n  stp q20, q21, [sp, #0x40]\n  str q22, [sp, #0x60]\n  stp x15, x16, [sp, #0x70]\n  str x17, [sp, #0x80]\n"
"  adr x16, cfg_vaddr\n  ldr w17, [x16]\n  sub x16, x16, x17\n"                       /* x16 = load base */
"  mov x17, #0xecc0\n  movk x17, #0x537, lsl #16\n  add x17, x16, x17\n"            /* x17 = MM */
"  ldr x15, [x17, #8]\n  sub x15, x15, x16\n  mov x16, #0xe300\n  movk x16, #0x1f, lsl #16\n  sub x15, x15, x16\n  mov x16, #0x7500\n  cmp x15, x16\n  b.hs .Lskip\\L\n"
"  ldr s16, [x17]\n  fcmp s16, #0.0\n  b.ls .Lskip\\L\n"
"  .if \\mode == 1\n  ldr d2, [sp, #0xf8]\n  .endif\n"                                  /* clipped path: point at [sp_orig + 0x58] */
"  ldp s17, s18, [x22]\n"                                                                /* centre */
"  fsub s19, s2, s17\n  mov s20, v2.s[1]\n  fsub s20, s20, s18\n"                       /* dx, dy */
"  fmov s21, #1.25000000\n  fdiv s21, s21, s16\n  fmul s21, s21, s20\n"                /* A / (0.8 R) * dy = 1.25 / R * dy */
"  fmov s22, #2.00000000\n  fsub s22, s22, s21\n"                                         /* (A + 1) - that */
"  fmov s21, #0.50000000\n  fmax s22, s22, s21\n"                                       /* never below 0.5 */
"  fmov s21, #3.00000000\n  fdiv s22, s21, s22\n"                                       /* f = K / den, K = 3.0 */
"  fmul s19, s19, s22\n  fmul s20, s20, s22\n  fadd s19, s19, s17\n  fadd s20, s20, s18\n"
"  mov v2.s[0], v19.s[0]\n  mov v2.s[1], v20.s[0]\n"
"  .if \\mode == 1\n  str d2, [sp, #0xf8]\n  .endif\n"
".Lskip\\L:\n"
"  .if \\mode == 1\n  tst w0, #0xff\n  .endif\n"
"  ldp q16, q17, [sp]\n  ldp q18, q19, [sp, #0x20]\n  ldp q20, q21, [sp, #0x40]\n  ldr q22, [sp, #0x60]\n  ldp x15, x16, [sp, #0x70]\n  ldr x17, [sp, #0x80]\n  add sp, sp, #0xa0\n"
".endm\n"
".global hook_pt_a\nhook_pt_a:\n  TILT 0, a\n  str d2, [sp, #0x58]\n  ret\n"
".global hook_pt_b\nhook_pt_b:\n  TILT 1, b\n  ret\n"
".global entry_hook\nentry_hook:\n"
"  adr x16, cfg_vaddr\n  ldr w17, [x16]\n  sub x16, x16, x17\n"
"  mov x17, #0xecc0\n  movk x17, #0x537, lsl #16\n  add x17, x16, x17\n"
"  str s2, [x17]\n  str x30, [x17, #8]\n"
"  mov x17, #0x4fd4\n  movk x17, #0x45, lsl #16\n  add x17, x16, x17\n"
"  sub sp, sp, #0x130\n  br x17\n");

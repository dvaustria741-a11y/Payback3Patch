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

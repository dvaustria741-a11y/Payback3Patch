/* On-foot HUD layout (GTA 6 style): bigger wanted stars at the top-right, ONE big weapon (icon, ammo, name) under them, money below.
 * The stock HUD draws every owned weapon as a slot (icon + ammo, the held one bright, the others dim) and tests taps on them; patch_layout.py skips the draw and the tap test of the other slots
 * (b.ne in the slot loop -> loop head, tbnz -> b), and entry hooks on the text (0x22f308) / glyph (0x24f004) draw functions rewrite the remaining calls by the caller's return address:
 *   stars (glyph 0x1d7, 3 sites: filled / empty glyph, scaled branch) -> 1.5x, right aligned at the top, the 6 stars counted per frame; glyph calls are redirected to the scaled glyph draw 0x24b4a4
 *   weapon icon (glyph, 1 site)   -> redirected to 0x24b4a4, fitted into a fixed box, right aligned under the stars
 *   ammo (3 text sites), weapon name (2: shadow + text), money (2: shadow + text) -> absolute positions (money: moved down)
 * Only on foot. Numbers are for a 2400 x 1080 screen (the stock layout was measured there) and scale with W / 2400, H / 1080. Return addresses are v3.0.5 (tools/port/map306.json maps them for 3.0.6). */
typedef unsigned int u32; typedef unsigned long u64; typedef unsigned char u8;
const volatile u32 cfg_vaddr = 0;
#define A_RW 0x2ac5db8ul
#define A_RH 0x2ac5dbcul
#define IN_VEHICLE 0x537e3d8ul
#define GW_FN 0x24f6b4ul
#define GH_FN 0x24f6d8ul
#define STAR_A 0x2013f4ul
#define STAR_B 0x2014acul
#define STAR_C 0x2013b4ul      /* the same stars through the scaled glyph draw (the other branch of the loop) */
#define STATE 0x537e680ul      /* float x of the last star, int stars drawn so far this frame (unused zero-initialised bss words, between the wheel and the trace table) */
#define AMMO_A 0x20e2b8ul      /* ammo text (pre-loop, "50" at 2158,63) */
#define AMMO_B 0x20e298ul      /* empty ammo text (2282,66) */
#define AMMO_C 0x20e7f0ul      /* ammo text +3,+3 */
#define NAME_SHADOW 0x20e620ul
#define NAME_MAIN 0x20e730ul
#define ICON 0x20e7b8ul
#define MONEY_SHADOW 0x2a3a08ul
#define MONEY_MAIN 0x2a3a24ul
/* design, in 2400 x 1080 px */
#define XR 2340.0f             /* right edge of the stars and the icon box */
#define STAR_STEP 38.0f        /* stock star spacing */
#define STAR_K 1.5f
#define STAR_Y 24.0f
#define BOX_W 170.0f           /* icon box */
#define BOX_H 115.0f
#define BOX_Y 130.0f
#define AMMO_Y 78.0f           /* text origin y (the visible text is about 22 px lower) */
#define NAME_Y 240.0f
#define MONEY_DY 105.0f
static inline u64 base(void) { u64 p; __asm__("adr %0, cfg_vaddr" : "=r"(p)); return p - cfg_vaddr; }
typedef float (*gdim_t)(u32);

/* r: the saved d0..d3 (s0 = r[0], s1 = r[2], s2 = r[4], s3 = r[6]); g: the saved x0..x3. Returns 1 = continue in the scaled glyph draw (id w0, colour w1, x0 y0 x1 y1 = s0..s3). */
int layout_fix(u32 kind, u64 lr, float* r, u64* g) {
    (void)kind;
    u64 b = base(); u64 off = lr - b;
    if (off > 0x400000ul || *(volatile u8*)(b + IN_VEHICLE)) return 0;
    float W = *(volatile float*)(b + A_RW), H = *(volatile float*)(b + A_RH);
    if (!(W > 200.0f && H > 200.0f)) return 0;
    float u = W / 2400.0f, v = H / 1080.0f, cx = (XR - BOX_W * 0.5f) * u;
    if (off == STAR_A || off == STAR_B || off == STAR_C) {
        u32 id = (u32)g[0]; if (id != 0x1d7) return 0;
        float gw = ((gdim_t)(b + GW_FN))(id), gh = ((gdim_t)(b + GH_FN))(id);
        if (!(gw > 1.0f && gh > 1.0f)) return 0;
        /* the loop draws the 6 stars left to right once per frame, whichever branch: count them (a smaller x than the last star = a new frame) instead of guessing the stock spacing */
        volatile float* lx = (volatile float*)(b + STATE); volatile int* li = (volatile int*)(b + STATE + 4);
        float x = r[0]; int i = *li; if (i < 0 || i > 5 || x < *lx - 1.0f) i = 0;
        *lx = x; *li = i + 1;
        float x1 = (XR - (float)(5 - i) * STAR_STEP * STAR_K) * u, wd = gw * STAR_K, ht = gh * STAR_K;
        r[0] = x1 - wd; r[2] = STAR_Y * v; r[4] = x1; r[6] = STAR_Y * v + ht;
        return off == STAR_C ? 0 : 1;         /* scaled call: just continue with the new rectangle */
    }
    if (off == ICON) {
        u32 id = (u32)g[0]; float gw = ((gdim_t)(b + GW_FN))(id), gh = ((gdim_t)(b + GH_FN))(id);
        if (!(gw > 1.0f && gh > 1.0f)) return 0;
        float bw = BOX_W * u, bh = BOX_H * v, k = bw / gw, k2 = bh / gh; if (k2 < k) k = k2;
        float wd = gw * k, ht = gh * k, x0 = XR * u - bw + (bw - wd) * 0.5f, y0 = BOX_Y * v + (bh - ht) * 0.5f;
        r[0] = x0; r[2] = y0; r[4] = x0 + wd; r[6] = y0 + ht;
        return 1;
    }
    if (off == AMMO_A || off == AMMO_B) { r[0] = cx - 67.0f * u; r[2] = AMMO_Y * v; return 0; }
    if (off == AMMO_C) { r[0] = cx - 67.0f * u + 3.0f * u; r[2] = AMMO_Y * v + 3.0f * v; return 0; }
    if (off == NAME_MAIN) { r[0] = cx - 147.0f * u; r[2] = NAME_Y * v; return 0; }
    if (off == NAME_SHADOW) { r[0] = cx - 147.0f * u; r[2] = NAME_Y * v + 2.0f * v; return 0; }
    if (off == MONEY_MAIN || off == MONEY_SHADOW) { r[2] += MONEY_DY * v; return 0; }
    return 0;
}

#define TRAMP(k) \
    ".global tramp" #k "\ntramp" #k ":\n" \
    "sub sp, sp, #0xb0\n stp x29, x30, [sp]\n stp x0, x1, [sp, #0x10]\n stp x2, x3, [sp, #0x20]\n stp x4, x5, [sp, #0x30]\n stp x6, x7, [sp, #0x40]\n stp x8, x9, [sp, #0x50]\n" \
    "stp d0, d1, [sp, #0x60]\n stp d2, d3, [sp, #0x70]\n stp d4, d5, [sp, #0x80]\n stp d6, d7, [sp, #0x90]\n" \
    "mov w0, #" #k "\n mov x1, x30\n add x2, sp, #0x60\n add x3, sp, #0x10\n bl layout_fix\n mov w10, w0\n" \
    "ldp x29, x30, [sp]\n ldp x0, x1, [sp, #0x10]\n ldp x2, x3, [sp, #0x20]\n ldp x4, x5, [sp, #0x30]\n ldp x6, x7, [sp, #0x40]\n ldp x8, x9, [sp, #0x50]\n" \
    "ldp d0, d1, [sp, #0x60]\n ldp d2, d3, [sp, #0x70]\n ldp d4, d5, [sp, #0x80]\n ldp d6, d7, [sp, #0x90]\n add sp, sp, #0xb0\n" \
    "cbnz w10, 1f\n" \
    ".global disp" #k "\ndisp" #k ":\n .word 0\n.global ret" #k "\nret" #k ":\n .word 0\n" \
    "1:\n.global sc" #k "\nsc" #k ":\n .word 0\n"
__asm__(".section .text.first,\"ax\"\n" TRAMP(0) TRAMP(1) TRAMP(2) ".global sctail\nsctail:\n .word 0\n .word 0\n.text\n");

/* On-foot HUD layout (GTA 6 style): stars to the top-right, the weapon / ammo / money cluster moved down to make room.
 * The stock code draws every element with the text (0x22f308) or glyph (0x24f004) function; those two functions get an entry hook (scripts/patch_layout.py, same trampoline as tools/trace):
 * layout_fix(kind, caller, regs) sees the caller's return address (found with the HUD draw trace, see README) and adds an offset to the x / y arguments (s0, s1) of the listed call sites.
 * Only on foot (not in a vehicle). Offsets are fractions of the screen width / height, so they follow the resolution.
 * Sites (v3.0.5 return addresses, mapped for 3.0.6 by tools/port/map306.json): wanted stars (glyph 0x1d7, two sites: filled / empty), weapon icon glyph, ammo text (+ shadow), weapon name (+ shadow), money text (+ shadow). */
typedef unsigned int u32; typedef unsigned long u64; typedef unsigned char u8;
const volatile u32 cfg_vaddr = 0;
#define A_RW 0x2ac5db8ul
#define A_RH 0x2ac5dbcul
#define IN_VEHICLE 0x537e3d8ul
typedef struct { u32 off; float dx, dy; } Rule;
#define STAR_DX 0.7717f      /* the stars start at x 262 of 2400 (0.109); 0.96 - 6 stars (190 px) from the right edge */
#define CL_DY 0.07f          /* the cluster moves down by 7 % of the height (the stars take its old top row) */
static const Rule RULES[] = {
    {0x2013f4, STAR_DX, 0}, {0x2014ac, STAR_DX, 0},
    {0x20e2b8, 0, CL_DY}, {0x20e298, 0, CL_DY}, {0x20e7f0, 0, CL_DY},      /* ammo text, empty ammo text (knife), ammo shadow */
    {0x20e620, 0, CL_DY}, {0x20e650, 0, CL_DY},                            /* weapon name + shadow */
    {0x20e7b8, 0, CL_DY},                                                  /* weapon icon glyph */
    {0x2a3a08, 0, CL_DY}, {0x2a3a24, 0, CL_DY},                            /* money + shadow */
};
static inline u64 base(void) { u64 p; __asm__("adr %0, cfg_vaddr" : "=r"(p)); return p - cfg_vaddr; }

/* r: the saved d0..d3 of the draw call (s0 = x, s1 = y are the low floats of d0, d1) */
void layout_fix(u32 kind, u64 lr, float* r) {
    (void)kind;
    u64 b = base(); u64 off = lr - b;
    if (off > 0x400000ul || *(volatile u8*)(b + IN_VEHICLE)) return;
    float W = *(volatile float*)(b + A_RW), H = *(volatile float*)(b + A_RH);
    if (!(W > 200.0f && H > 200.0f)) return;
    for (u32 i = 0; i < sizeof(RULES) / sizeof(RULES[0]); i++)
        if (RULES[i].off == off) { r[0] += RULES[i].dx * W; r[2] += RULES[i].dy * H; return; }
}

#define TRAMP(k) \
    ".global tramp" #k "\ntramp" #k ":\n" \
    "sub sp, sp, #0xb0\n stp x29, x30, [sp]\n stp x0, x1, [sp, #0x10]\n stp x2, x3, [sp, #0x20]\n stp x4, x5, [sp, #0x30]\n stp x6, x7, [sp, #0x40]\n stp x8, x9, [sp, #0x50]\n" \
    "stp d0, d1, [sp, #0x60]\n stp d2, d3, [sp, #0x70]\n stp d4, d5, [sp, #0x80]\n stp d6, d7, [sp, #0x90]\n" \
    "mov w0, #" #k "\n mov x1, x30\n add x2, sp, #0x60\n bl layout_fix\n" \
    "ldp x29, x30, [sp]\n ldp x0, x1, [sp, #0x10]\n ldp x2, x3, [sp, #0x20]\n ldp x4, x5, [sp, #0x30]\n ldp x6, x7, [sp, #0x40]\n ldp x8, x9, [sp, #0x50]\n" \
    "ldp d0, d1, [sp, #0x60]\n ldp d2, d3, [sp, #0x70]\n ldp d4, d5, [sp, #0x80]\n ldp d6, d7, [sp, #0x90]\n add sp, sp, #0xb0\n" \
    ".global disp" #k "\ndisp" #k ":\n .word 0\n.global ret" #k "\nret" #k ":\n .word 0\n"
__asm__(".section .text.first,\"ax\"\n" TRAMP(0) TRAMP(1) ".text\n");

/* Draw trace (diagnostic, built only when the workflow input hud_trace is ticked): finds which code draws which on-screen element.
 * Entry hooks on seven draw functions (text 0x22f308, glyph 0x24f004, scaled glyph 0x24b4a4, glyph with 3 args 0x24f8b8, rotated / scaled glyph 0x24f704, quad / panel 0x251a98, 0x24c7cc): patch_trace.py replaces the first instruction of each
 * with `b trampK`; the trampoline saves the argument registers, calls trace_log(kind, caller address, x0..x3, s0..s3), restores them, runs the displaced first instruction and jumps to the
 * function + 4. trace_log keeps one entry per (kind, call site) for every draw made while the PAUSE SCREEN is open (map, pins, pin popup), in a table at TRC.
 * The pause screen is recognised by its "Resume" text: the first "Resume" draw after the on-foot HUD was shown clears the table and sets `paused`; tools/hud/hud.c trace_show() prints the
 * table (three columns) when the on-foot HUD is back and clears `paused`. Top bar (y < 16 % of the screen) and the right menu column (text at x > 75 %) are skipped, they are the same on every pause screen.
 * kind 4 rotated / scaled glyph (w0 = id, x/y = s0, s1), 5 quad / panel (w0 shown as hex, s0..s3), 6 function 0x24c7cc (w0 shown as hex, s0, s1).
 * kind 0 text (string = x1, x/y = s0, s1), 1 glyph (id = w0, x/y = s0, s1), 2 scaled glyph (id = w0, x0 y0 x1 y1 = s0..s3), 3 glyph 0x24f8b8 (w0 = id, x/y = s0, s1). */
typedef unsigned int u32; typedef unsigned long u64; typedef unsigned char u8; typedef unsigned short u16;
const volatile u32 cfg_vaddr = 0;
const volatile u32 cfg_mode = 0;     /* 0: draws while the pause screen is open (default); 1: vehicle HUD mode, every draw of the HUD while in a vehicle (patch_trace.py, P3_TRACE_MODE=vehicle) */
#define IN_VEHICLE 0x537e3d8ul
#define TEXT_FN 0x22f308ul
#define A_RW 0x2ac5db8ul
#define A_RH 0x2ac5dbcul
#define TRC 0x537e700ul
#define NENT 46
typedef struct { u32 off; u16 hits; u8 kind, pad; short x, y, x2, y2; char s[12]; } Ent;   /* 28 bytes */
typedef struct { u32 n, tot, paused, pad; Ent e[NENT]; } Trc;                          /* 1304 bytes, the free .bss range ends at TRC + 0x558 */
static inline u64 base(void) { u64 p; __asm__("adr %0, cfg_vaddr" : "=r"(p)); return p - cfg_vaddr; }

void trace_log(u32 kind, u64 lr, u64 a0, u64 a1, u64 a2, u64 a3, float s0, float s1, float s2, float s3) {
    u64 b = base(); float W = *(volatile float*)(b + A_RW), H = *(volatile float*)(b + A_RH);
    (void)a2; (void)a3;
    if (!(W > 200.0f && H > 200.0f)) return;
    u64 off = lr - b;
    if (off >= 0x5380000ul) return;                  /* our own draws (the patch cave) */
    Trc* t = (Trc*)(b + TRC);
    int veh = 0;
    if (cfg_mode == 1) {                              /* vehicle HUD mode: whole screen, no pause logic; the text function's own per-character glyph calls are skipped */
        if (!*(volatile u8*)(b + IN_VEHICLE) || (off >= TEXT_FN && off < TEXT_FN + 0xc00ul)) return;
        veh = 1; t->pad = 1; t->paused = 0;
    }
    if (kind == 0 && !veh) {
        const char* p = (const char*)a1;
        if ((u64)p > 0x10000 && p[0] == 'R' && p[1] == 'e' && p[2] == 's' && p[3] == 'u' && p[4] == 'm' && p[5] == 'e' && p[6] == 0 && !t->paused) { t->n = 0; t->tot = 0; t->paused = 1; }
    }
    if (!veh && !t->paused) return;
    if (!veh && (s1 < H * 0.16f || (kind == 0 && s0 > W * 0.75f))) return;
    Ent* e = 0;
    t->tot++;
    for (u32 i = 0; i < t->n && i < NENT; i++) if (t->e[i].kind == kind && t->e[i].off == (u32)off) { e = &t->e[i]; break; }
    if (!e) {
        if (t->n >= NENT) return;
        e = &t->e[t->n]; e->kind = (u8)kind; e->off = (u32)off; e->hits = 0;
        for (int k = 0; k < 12; k++) e->s[k] = 0;
        if (kind == 0) { const char* p = (const char*)a1; if ((u64)p > 0x10000) for (int k = 0; k < 11 && p[k] >= 32 && p[k] < 127; k++) e->s[k] = p[k]; }
        else { u32 id = (u32)a0; for (int k = 0; k < 4; k++) e->s[k] = "0123456789abcdef"[(id >> (12 - 4 * k)) & 15]; }
        t->n++;
    }
    if (e->hits < 65535) e->hits++;
    e->x = (short)s0; e->y = (short)s1; e->x2 = (short)s2; e->y2 = (short)s3;
}

#define TRAMP(k) \
    ".global tramp" #k "\ntramp" #k ":\n" \
    "sub sp, sp, #0xb0\n stp x29, x30, [sp]\n stp x0, x1, [sp, #0x10]\n stp x2, x3, [sp, #0x20]\n stp x4, x5, [sp, #0x30]\n stp x6, x7, [sp, #0x40]\n stp x8, x9, [sp, #0x50]\n" \
    "stp d0, d1, [sp, #0x60]\n stp d2, d3, [sp, #0x70]\n stp d4, d5, [sp, #0x80]\n stp d6, d7, [sp, #0x90]\n" \
    "mov w0, #" #k "\n mov x1, x30\n ldp x2, x3, [sp, #0x10]\n ldp x4, x5, [sp, #0x20]\n bl trace_log\n" \
    "ldp x29, x30, [sp]\n ldp x0, x1, [sp, #0x10]\n ldp x2, x3, [sp, #0x20]\n ldp x4, x5, [sp, #0x30]\n ldp x6, x7, [sp, #0x40]\n ldp x8, x9, [sp, #0x50]\n" \
    "ldp d0, d1, [sp, #0x60]\n ldp d2, d3, [sp, #0x70]\n ldp d4, d5, [sp, #0x80]\n ldp d6, d7, [sp, #0x90]\n add sp, sp, #0xb0\n" \
    ".global disp" #k "\ndisp" #k ":\n .word 0\n.global ret" #k "\nret" #k ":\n .word 0\n"
__asm__(".section .text.first,\"ax\"\n" TRAMP(0) TRAMP(1) TRAMP(2) TRAMP(3) TRAMP(4) TRAMP(5) TRAMP(6) ".text\n");

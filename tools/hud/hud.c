/* Custom HUD images, Payback 3 v3.0.5 arm64. Chains onto the two on-foot pause-button draws (also run while driving).
 * The UI atlas is RGBA4444 (tools/atlas/rgba4444.py): an image is stored as it is (true colour) and drawn with a white vertex colour,
 * or as a white mask tinted by the vertex colour (hud.json "rgb").
 * Each mask is drawn by borrowing the pause glyph's loaded table entry for one call (no new glyph ids). */
typedef unsigned int u32; typedef unsigned long u64; typedef unsigned short u16; typedef unsigned char u8;
typedef struct { float yoff, u0, v0, u1, v1, w, h; } Glyph;                       /* 28 bytes, read from 0x24f004 */
typedef struct { float dx, dy; u16 x, y, w, h; u32 rgb; u32 show; } Layer;          /* show: 1 foot, 2 vehicle, 3 both */
typedef void (*site_t)(u32, u32, float, float, float, float);
typedef void (*draw_t)(u32, u32, float, float);
const volatile u32 cfg_vaddr = 0, cfg_prev_a = 0, cfg_prev_b = 0, cfg_table = 0, cfg_count = 0;
const volatile u32 cfg_rx = 0, cfg_ry = 0, cfg_rw = 0, cfg_rh = 0;                  /* pause glyph rect in atlas px */
#define TABLE 0x2f99e44ul
#define DRAW 0x24f004ul
#define IN_VEHICLE 0x537e3d8ul /* flag kept by patch_camera_btn.py */
#define SCOPE 0x537e480ul /* u32 state (0 hidden, 1 shown, 2 on), f32 x, y, w, h: written by tools/camera_btn/camera_btn.S */
#define REF 0x1a2
#define SLOT 0x2faeb70ul /* i32 local slot */
#define PEDTAB 0x2fb2d40ul /* 256 byte entries, u16 ped id at +0xc2 (or +0xc0 when +0xc2 is 0xffff) */
#define PEDS 0x2faed38ul /* ped pointers by id (same lookup as the Scope code in camera_btn.S) */
#define DIAG 0x537ec58ul /* unused zero-initialised words in the patch_menu .bss page */
#define DUMP 0x1000
#define MAXSNAP 60
typedef struct { long sec, nsec; } Time;
typedef struct { u64 last, start; long fd; u32 n; u32 pad; } Diag;

static inline u64 base(void) { u64 p; __asm__("adr %0, cfg_vaddr" : "=r"(p)); return p - cfg_vaddr; }

static long sys(long n, long a, long b, long c, long d) {
    register long x8 __asm__("x8") = n, x0 __asm__("x0") = a, x1 __asm__("x1") = b, x2 __asm__("x2") = c, x3 __asm__("x3") = d;
    __asm__ volatile("svc 0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2), "r"(x3) : "memory", "cc");
    return x0;
}
static u64 now_us(void) { Time t; sys(113, 1, (long)&t, 0, 0); return (u64)t.sec * 1000000 + t.nsec / 1000; }
static void diag_frame(void) {
    Diag* g = (Diag*)(base() + DIAG); if (g->n >= MAXSNAP) return;
    u64 b = base(); long slot = *(volatile int*)(b + SLOT);
    if (slot < 0 || slot > 15) return;
    const u8* e = (const u8*)(b + PEDTAB + slot * 256);
    u32 id = *(const u16*)(e + 0xc2); if (id == 0xffff) id = *(const u16*)(e + 0xc0);
    if (id & 0x8000) return;
    u64 p = *(volatile u64*)(b + PEDS + id * 8);
    if (p < 0x10000 || (p & 7) || (p >> 47)) return;
    u64 t = now_us();
    if (!g->start) g->start = g->last = t;
    if (t - g->last < 2000000 && g->n) return;
    if (!g->fd) { long fd = sys(56, -100, (long)"/storage/emulated/0/Download/P3Obj.bin", 0x241, 0644); if (fd < 0) { g->n = MAXSNAP; return; } g->fd = fd; }
    g->last = t;
    if (sys(64, g->fd, (long)p, DUMP, 0) != DUMP) { g->n++; return; }
    u64 hdr[2] = { (t - g->start) / 1000, p };
    sys(64, g->fd, (long)hdr, 16, 0);
    if (++g->n >= MAXSNAP) sys(57, g->fd, 0, 0, 0);
}
static void images(u32 col, float px, float py) {
    diag_frame();
    u64 b = base(); Glyph* g = (Glyph*)(b + TABLE) + REF; Glyph s = *g;
    if (!(s.w > 0) || !(s.h > 0)) return;
    float su = (s.u1 - s.u0) / cfg_rw, sv = (s.v1 - s.v0) / cfg_rh, kx = s.w / cfg_rw, ky = s.h / cfg_rh;
    u32 state = *(volatile u8*)(b + IN_VEHICLE) ? 2 : 1, a = col >> 24;
    const Layer* l = (const Layer*)(b + cfg_table);
    for (u32 i = 0; i < cfg_count; i++, l++) {
        if (l->show == 4) {                      /* Scope button icon: sits in the box camera_btn.S computed, drawn twice while Scope is on */
            u32 st = *(volatile u32*)(b + SCOPE); const float* p = (const float*)(b + SCOPE + 4);
            if (state != 1 || !st) continue;
            g->yoff = 0; g->w = p[2]; g->h = p[3];
            g->u0 = s.u0 + ((int)l->x - (int)cfg_rx) * su; g->u1 = g->u0 + l->w * su;
            g->v0 = s.v0 + ((int)l->y - (int)cfg_ry) * sv; g->v1 = g->v0 + l->h * sv;
            for (u32 k = 0; k < st; k++) ((draw_t)(b + DRAW))(REF, l->rgb | (a << 24), p[0], p[1]);
            continue;
        }
        if (!(l->show & state)) continue;
        g->yoff = 0; g->w = l->w * kx; g->h = l->h * ky;
        g->u0 = s.u0 + ((int)l->x - (int)cfg_rx) * su; g->u1 = g->u0 + l->w * su;
        g->v0 = s.v0 + ((int)l->y - (int)cfg_ry) * sv; g->v1 = g->v0 + l->h * sv;
        ((draw_t)(b + DRAW))(REF, l->rgb | (a << 24), px + l->dx * s.w, py + l->dy * s.h);
    }
    *g = s;
}
void __attribute__((section(".text.first"), used)) hook_a(u32 id, u32 col, float x, float y, float z, float w) {
    ((site_t)(base() + cfg_prev_a))(id, col, x, y, z, w); images(col, x, y);
}
void __attribute__((used)) hook_b(u32 id, u32 col, float x, float y, float z, float w) {
    ((site_t)(base() + cfg_prev_b))(id, col, x, y, z, w); images(col, x, y);
}

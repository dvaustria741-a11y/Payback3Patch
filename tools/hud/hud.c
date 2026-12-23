/* Custom HUD images, Payback 3 v3.0.5 arm64. Chains onto the two on-foot pause-button draws (also run while driving).
 * The UI atlas is luminance+alpha, so each image is stored as white masks, one per colour, tinted at draw time.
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

static inline u64 base(void) { u64 p; __asm__("adr %0, cfg_vaddr" : "=r"(p)); return p - cfg_vaddr; }

static void images(u32 col, float px, float py) {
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
            u32 rgb = l->rgb;
            if (st == 2) {                       /* DIAGNOSTIC: icon colour = last decision of aim_hook for the local player */
                u32 c = *(volatile u8*)(b + SCOPE + 0x20);
                rgb = c == 7 ? 0x0000FF00 : c == 6 ? 0x000080FF : c == 3 ? 0x0000FFFF : c == 5 ? 0x00FF0000 : c == 0 ? 0x000000FF : c == 1 ? 0x00FF00FF : rgb;
            }
            for (u32 k = 0; k < st; k++) ((draw_t)(b + DRAW))(REF, rgb | (a << 24), p[0], p[1]);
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

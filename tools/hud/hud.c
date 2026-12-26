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
#define SCOPE_GLYPH 0x2a2 /* our own Scope icon glyph (patch_glyphs.py): atlas rect 1190,1692,135,135, the UV reference */
#define SLOT 0x2faeb70ul /* i32 local slot */
#define PEDTAB 0x2fb2d40ul /* 256 byte entries, u16 ped id at +0xc2 (or +0xc0 when +0xc2 is 0xffff) */
#define PEDS 0x2faed38ul /* ped pointers by id (same lookup as the Scope code in camera_btn.S) */
#define HP 0x537ec58ul /* unused zero-initialised words in the patch_menu .bss page: Health state */
#define HP_OFF 0x600 /* i16 health of a ped, 100 = full (watched: 100 for most peds, 62 for a hurt one) */
#define HP_MAX 100 /* floor of the bar's full value; the real full value is the highest health seen on this ped (spawn health is 125 via 0x38baec, 100 on one branch at 0x3512a0, 800 on another at 0x2fc4ec) */
#define HOLD_US 3000000ul /* the bar stays fully visible this long after health changed, then fades out over FADE_US */
#define FADE_US 1500000ul
typedef struct { long sec, nsec; } Time;
typedef struct { u64 changed; int last; int pad; u64 ped; int max; int pad2; } Health;   /* 32 bytes at HP */

static inline u64 base(void) { u64 p; __asm__("adr %0, cfg_vaddr" : "=r"(p)); return p - cfg_vaddr; }

static long sys(long n, long a, long b, long c, long d) {
    register long x8 __asm__("x8") = n, x0 __asm__("x0") = a, x1 __asm__("x1") = b, x2 __asm__("x2") = c, x3 __asm__("x3") = d;
    __asm__ volatile("svc 0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2), "r"(x3) : "memory", "cc");
    return x0;
}
/* Fault-safe read: the kernel copies the bytes into a non-blocking pipe, a bad address gives EFAULT instead of a crash (a freed ped is not detectable otherwise).
 * Pipe fds are kept in the Health pad words (+1, 0 = not created yet); the pipe is drained after every read. */
static int safe_read(Health* s, const void* src, void* dst, long n) {
    if (!s->pad || !s->pad2) {
        int fd[2]; if (sys(59, (long)fd, 04000, 0, 0) < 0) return 0;      /* pipe2(O_NONBLOCK) */
        s->pad = fd[0] + 1; s->pad2 = fd[1] + 1;
    }
    if (sys(64, s->pad2 - 1, (long)src, n, 0) != n) return 0;               /* write(wfd, src, n) */
    return sys(63, s->pad - 1, (long)dst, n, 0) == n;                       /* read(rfd, dst, n) */
}
static u64 now_us(void) { Time t; sys(113, 1, (long)&t, 0, 0); return (u64)t.sec * 1000000 + t.nsec / 1000; }
/* Fraction of full health (0..1) and the bar's alpha factor (0..1); returns 0 when there is no local ped or the bar is hidden. */
static int health(float* frac, float* fade) {
    u64 b = base(); long slot = *(volatile int*)(b + SLOT);
    if (slot < 0 || slot > 15) return 0;
    const u8* e = (const u8*)(b + PEDTAB + slot * 256);
    u32 id = *(const u16*)(e + 0xc2); if (id == 0xffff) id = *(const u16*)(e + 0xc0);
    if (id & 0x8000) return 0;
    Health* s = (Health*)(b + HP); u64 p = 0; short hs = 0;
    if (!safe_read(s, (const void*)(b + PEDS + id * 8), &p, 8)) return 0;
    if (p < 0x10000 || (p & 7) || (p >> 47)) return 0;
    if (!safe_read(s, (const void*)(p + HP_OFF), &hs, 2)) return 0;
    int h = hs; if (h < 0) h = 0;
    u64 t = now_us();
    if (s->ped != p) { s->ped = p; s->max = HP_MAX; s->last = 0; }
    if (h > s->max) s->max = h;
    if (!s->last) { s->last = h + 1; s->changed = 0; } else if (s->last != h + 1) { s->last = h + 1; s->changed = t; }
    *frac = (float)h / s->max; *fade = 1.0f;   /* always visible (the hold/fade timing below is unused on purpose) */
    return 1;
}
static void images(u32 col, float px, float py) {
    u64 b = base(); Glyph* g = (Glyph*)(b + TABLE) + REF; Glyph s = *g;
    if (!(s.w > 0) || !(s.h > 0)) return;
    float kx = s.w / cfg_rw, ky = s.h / cfg_rh;
    /* UV of atlas px (x, y) = (ou + x * ku, ov + y * kv). Scaling from the pause glyph's rect is off by about 2 % (measured in game: images 1700+ rows down the atlas
     * lose their top 5-12 rows, the health fill showed an empty strip on top), so the reference is the Scope glyph (known rect 1190,1692,135,135). If its table entry
     * is plain pixel/2048 UVs (it should be) the absolute mapping is used, else its own scale, else (no Scope glyph) the pause glyph like before. */
    float ou, ov, ku, kv;
    {
        Glyph sc = *((Glyph*)(b + TABLE) + SCOPE_GLYPH);
        float x0 = sc.u0 * 2048.0f - 1190.0f, y0 = sc.v0 * 2048.0f - 1692.0f, ex = (sc.u1 - sc.u0) * 2048.0f - 135.0f, ey = (sc.v1 - sc.v0) * 2048.0f - 135.0f;
        x0 = x0 < 0 ? -x0 : x0; y0 = y0 < 0 ? -y0 : y0; ex = ex < 0 ? -ex : ex; ey = ey < 0 ? -ey : ey;
        if (x0 < 4.0f && y0 < 4.0f && ex < 6.0f && ey < 6.0f) { ou = 0.0f; ov = 0.0f; ku = 1.0f / 2048.0f; kv = 1.0f / 2048.0f; }
        else if (sc.u1 > sc.u0 && sc.v1 > sc.v0) { ku = (sc.u1 - sc.u0) / 135.0f; kv = (sc.v1 - sc.v0) / 135.0f; ou = sc.u0 - 1190.0f * ku; ov = sc.v0 - 1692.0f * kv; }
        else { ku = (s.u1 - s.u0) / cfg_rw; kv = (s.v1 - s.v0) / cfg_rh; ou = s.u0 - (float)cfg_rx * ku; ov = s.v0 - (float)cfg_ry * kv; }
    }
    u32 state = *(volatile u8*)(b + IN_VEHICLE) ? 2 : 1, a = col >> 24;
    const Layer* l = (const Layer*)(b + cfg_table);
    float frac = 0, fade = 0; int hp = health(&frac, &fade);
    for (u32 i = 0; i < cfg_count; i++, l++) {
        if (l->show >= 5) {                      /* health bar: 5 = fill (cropped to the health fraction), 6 = frame; only while health changed recently */
            if (!hp || (l->show == 5 && !(frac > 0))) continue;
            float f = l->show == 5 ? frac : 1.0f;
            g->yoff = 0; g->w = l->w * kx * f; g->h = l->h * ky;
            g->u0 = ou + (float)l->x * ku; g->u1 = g->u0 + l->w * ku * f;
            g->v0 = ov + (float)l->y * kv; g->v1 = g->v0 + l->h * kv;
            ((draw_t)(b + DRAW))(REF, l->rgb | ((u32)((float)a * fade) << 24), px + l->dx * s.w, py + l->dy * s.h);
            continue;
        }
        if (l->show == 4) {                      /* Scope button icon: sits in the box camera_btn.S computed, drawn twice while Scope is on */
            u32 st = *(volatile u32*)(b + SCOPE); const float* p = (const float*)(b + SCOPE + 4);
            if (state != 1 || !st) continue;
            g->yoff = 0; g->w = p[2]; g->h = p[3];
            g->u0 = ou + (float)l->x * ku; g->u1 = g->u0 + l->w * ku;
            g->v0 = ov + (float)l->y * kv; g->v1 = g->v0 + l->h * kv;
            for (u32 k = 0; k < st; k++) ((draw_t)(b + DRAW))(REF, l->rgb | (a << 24), p[0], p[1]);
            continue;
        }
        if (!(l->show & state)) continue;
        g->yoff = 0; g->w = l->w * kx; g->h = l->h * ky;
        g->u0 = ou + (float)l->x * ku; g->u1 = g->u0 + l->w * ku;
        g->v0 = ov + (float)l->y * kv; g->v1 = g->v0 + l->h * kv;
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

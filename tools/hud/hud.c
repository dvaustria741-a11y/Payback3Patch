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
#define VFILL 0x4e3ae0u /* vehicle bar fill colour, BGR like Layer.rgb (= #E03A4E red, matches the car frame outline) */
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
/* The player entry's object (PEDTAB + slot * 256, u16 id at +0xc2, or +0xc0 when +0xc2 is 0xffff) is the PED on foot but the VEHICLE while driving (measured with the helmet
 * diagnostics: type info (object+0x18) byte +0x41 is 1 for a ped, 0 for a vehicle). The bar used to read +0x600 of whatever that object was, so in a vehicle it showed the vehicle's health.
 * Now: a type-1 object is learned as the player's ped (VState.pedid, same idea as helmet.c); while driving the ped comes from that id, else (game loaded already in the vehicle)
 * from a scan for the rider (ped+0x648 == the vehicle, seat byte ped+0xa6c == 0, same test as helmet.c). The vehicle's own health is the int16 at +0x600 of its object
 * (the value the old code showed while driving), full value = highest seen on that vehicle (minimum VH_MAX). */
#define VS 0x537ec78ul /* VehicleState: 24 bytes in the free bss words after the Health state (ends 0x537ec78), before the minimap words (0x537ecc0) */
#define VH_MAX 100
typedef struct { u64 veh; int max; u32 pedid; u32 scan; u32 pad; } VState;
static u64 obj_of(Health* s, u64 b, u32 id) {
    if (id & 0x8000) return 0;
    u64 p = 0;
    if (!safe_read(s, (const void*)(b + PEDS + (u64)id * 8), &p, 8)) return 0;
    if (p < 0x10000 || (p & 7) || (p >> 47)) return 0;
    return p;
}
static int kind_of(Health* s, u64 o) {            /* type byte (+0x18 -> +0x41): 1 ped, 0 vehicle, 255 unreadable */
    u64 ti = 0; u8 k = 0;
    if (!o || !safe_read(s, (const void*)(o + 0x18), &ti, 8) || ti < 0x10000 || (ti & 7) || (ti >> 47)) return 255;
    return safe_read(s, (const void*)(ti + 0x41), &k, 1) ? k : 255;
}
static u64 find_rider(Health* s, VState* v, u64 b, u64 veh) {
    for (int n = 0; n < 24; n++) {
        u32 id = (v->scan + (u32)n) & 2047; u64 o = obj_of(s, b, id), q = 0; u8 seat = 1;
        if (o && o != veh && kind_of(s, o) == 1 && safe_read(s, (const void*)(o + 0x648), &q, 8) && q == veh && safe_read(s, (const void*)(o + 0xa6c), &seat, 1) && seat == 0) { v->pedid = id + 1; v->scan = id; return o; }
    }
    v->scan = (v->scan + 24) & 2047; return 0;
}
/* Ped health fraction (0..1) and the bar's alpha factor; *vfrac = vehicle health fraction while driving, -1 when not in a vehicle.
 * Returns 1 when the ped bar can be drawn (a failed ped read draws no ped bar). */
static int health(float* frac, float* fade, float* vfrac) {
    *vfrac = -1.0f;
    u64 b = base(); long slot = *(volatile int*)(b + SLOT);
    if (slot < 0 || slot > 15) return 0;
    const u8* e = (const u8*)(b + PEDTAB + slot * 256);
    u32 id = *(const u16*)(e + 0xc2); if (id == 0xffff) id = *(const u16*)(e + 0xc0);
    if (id & 0x8000) return 0;
    Health* s = (Health*)(b + HP); VState* v = (VState*)(b + VS);
    u64 o = obj_of(s, b, id); if (!o) return 0;
    int k = kind_of(s, o); u64 p = 0, veh = 0;
    if (k == 0) veh = o; else p = o;                                    /* 255 (type unreadable) counts as the ped like before */
    if (k == 1) v->pedid = id + 1;
    if (!p) {                                                           /* driving: the ped is the learned one, else the rider of this vehicle */
        p = v->pedid ? obj_of(s, b, v->pedid - 1) : 0;
        if (!p || kind_of(s, p) != 1) p = find_rider(s, v, b, veh);
    }
    if (!veh && p && *(volatile u8*)(b + IN_VEHICLE)) {                 /* the entry only points at the vehicle for a moment after getting in; the ped's own vehicle link (ped+0x648, as in helmet.c) is always there (log + recording 2026-12-29: F1 with the entry back on the ped) */
        u64 q = 0;
        if (safe_read(s, (const void*)(p + 0x648), &q, 8) && q >= 0x10000 && !(q & 7) && !(q >> 47) && kind_of(s, q) == 0) veh = q;
    }
    u64 t = now_us();
    if (veh) {
        short vs = 0;
        if (v->veh != veh) { v->veh = veh; v->max = VH_MAX; }
        if (safe_read(s, (const void*)(veh + HP_OFF), &vs, 2)) {
            int vh = vs; if (vh < 0) vh = 0;
            if (vh > v->max) v->max = vh;
            *vfrac = (float)vh / v->max;
        }
    }
    if (!p) return 0;
    short hs = 0;
    if (!safe_read(s, (const void*)(p + HP_OFF), &hs, 2)) return 0;
    int h = hs; if (h < 0) h = 0;
    if (s->ped != p) { s->ped = p; s->max = HP_MAX; s->last = 0; }
    if (h > s->max) s->max = h;
    if (!s->last) { s->last = h + 1; s->changed = 0; } else if (s->last != h + 1) { s->last = h + 1; s->changed = t; }
    *frac = (float)h / s->max; *fade = 1.0f;   /* always visible (the hold/fade timing below is unused on purpose) */
    return 1;
}

/* ---- Weapon wheel (hold the top-right weapon area): GTA V style wheel (NO slow motion: writing the world step multiplier 0x5e1854 also scaled the renderer's time-based effects, washed-out shading and flashes in game) ----
 * Sprites (layers with show == 7, assets/hud/wheel_*.png): the top-right quarter of the ring (drawn 4 times, mirrored) and 3 selected-slot wedges (slots 0, 1, 2, mirrored for the rest); the atlas has no room for a full ring.
 * Icons are the stock weapon-list glyphs, names the stock phrase ids (both decoded from 0x20e330..0x20e798, the stock weapon list).
 * Game data (lib-relative): equip 0x27e54c(ped, weapon id), ammo 0x267ba8(ped, id) (0 = not owned), held weapon i32 at ped+0x604, stock weapon order table 0x6deb8,
 * world step multiplier f32 0x5e1854 (1.0 normal; the world step 0x3c6348 reads it, about 50 simulation sites scale by it), finger arrays (20 slots, touch handler 0x112cd8..0x113600):
 * down flag u8 0x5e2ca0, start x/y i32 0x5e2bec / 0x5e2c3c, current x/y i32 0x5e2b4c / 0x5e2b9c (the arrays the tap position TX/TY is copied from).
 * Not tested in game. */
#define A_RW 0x2ac5db8ul
#define A_RH 0x2ac5dbcul
#define A_TX 0x5d6570ul
#define A_PAUSE 0x2f54645ul
#define F_ACT 0x5e2ca0ul
#define F_SX 0x5e2bec
#define F_SY 0x5e2c3c
#define F_CX 0x5e2b4c
#define F_CY 0x5e2b9c
#define EQUIP_FN 0x27e54cul
#define AMMO_FN 0x267ba8ul
#define STR_FN 0x2ffd64ul
#define TEXT_FN 0x22f308ul
#define MEAS_FN 0x22eb58ul
#define GLYPH_SC 0x24b4a4ul
#define GW_FN 0x24f6b4ul
#define GH_FN 0x24f6d8ul
#define CLICK_FN 0x1caa50ul
#define WH 0x537e5c0ul          /* unused zero-initialised words in the patch_menu .bss page, after the Helmet state (0x537e558) */
#define HOLD_WHEEL_US 350000ul  /* hold time on the weapon area before the wheel opens */
typedef struct { u64 t0; u64 ped; int open, fing, sel, rfd, wfd, n; int ids[8]; int ammo[8]; } Wheel;   /* 104 bytes at WH */
typedef struct { u64 b; Glyph* g; float ou, ov, ku, kv; u32 a; } Env;
typedef int (*i2_t)(u64, int);
typedef void (*eq_t)(u64, int);
typedef const char* (*str_t)(u32);
typedef float (*meas_t)(int, const char*, int);
typedef void (*text_t)(int, const char*, u32, int, float, float);
typedef void (*scg_t)(u32, u32, float, float, float, float);
typedef float (*gdim_t)(u32);
typedef void (*click_t)(u32, u32);
static const int WTAB[12] = {0, 0xd, 5, 2, 3, 0x69, 4, 0x68, 1, 0xe, 0x64, 0x65};     /* stock weapon list order */
static const unsigned short WICON[12] = {0x1c1, 0x1c2, 0x1c3, 0x1c7, 0x1c9, 0x1cc, 0x1c8, 0x1cb, 0x1c6, 0x1ca, 0x1c5, 0x1c4};   /* icon glyph per WTAB entry */
static const unsigned short WNAME[12] = {0x799, 0x790, 0x782, 0x77f, 0x780, 0xf64, 0x781, 0xf63, 0x77e, 0x791, 0x79a, 0x79b};   /* phrase id per WTAB entry */
static const float UX[8] = {0, 0.70710678f, 1, 0.70710678f, 0, -0.70710678f, -1, -0.70710678f}, UY[8] = {-1, -0.70710678f, 0, 0.70710678f, 1, 0.70710678f, 0, -0.70710678f};

static int wread(Wheel* w, const void* src, void* dst, long n) {
    if (!w->rfd || !w->wfd) {
        int fd[2]; if (sys(59, (long)fd, 04000, 0, 0) < 0) return 0;
        w->rfd = fd[0] + 1; w->wfd = fd[1] + 1;
    }
    if (sys(64, w->wfd - 1, (long)src, n, 0) != n) return 0;
    return sys(63, w->rfd - 1, (long)dst, n, 0) == n;
}
/* local ped: same lookup as health() (player entry id at +0xc2, +0xc0 when that is 0xffff) -> object pointer table; fault-safe read, pointer sanity checks only */
static u64 wped(Wheel* w) {
    u64 b = base(); long slot = *(volatile int*)(b + SLOT), p = 0;
    if (slot < 0 || slot > 15) return 0;
    const u8* e = (const u8*)(b + PEDTAB + slot * 256);
    u32 id = *(const u16*)(e + 0xc2); if (id == 0xffff) id = *(const u16*)(e + 0xc0);
    if (id & 0x8000) return 0;
    if (!wread(w, (const void*)(b + PEDS + (u64)id * 8), &p, 8) || p < 0x10000 || (p & 7) || (p >> 47)) return 0;
    return (u64)p;
}
static void wclose(Wheel* w, u64 b, int id) {
    w->open = 0; w->fing = -1; w->t0 = 0;
    if (id < 0) return;
    u64 p = wped(w); int held = -1;
    if (p && p == w->ped && wread(w, (const void*)(p + 0x604), &held, 4) && held != id) {
        ((eq_t)(b + EQUIP_FN))(p, id); ((click_t)(b + CLICK_FN))(0x20, 0xac44);
    }
}
static int itoa_(char* o, int v) {
    char t[12]; int n = 0, k = 0;
    if (v < 0) { o[k++] = '-'; v = -v; }
    if (v == 0) t[n++] = '0';
    while (v > 0) { t[n++] = (char)('0' + v % 10); v /= 10; }
    while (n > 0) o[k++] = t[--n];
    o[k] = 0; return k;
}
static void blit(Env* e, const Layer* l, float x, float y, float w, float h, int fh, int fv, int inset) {   /* fh / fv: mirror (the ring is one quarter, drawn four times); inset: the quarter's left and bottom edges are the ring's centre lines, sample half a texel inside them so the bilinear filter does not blend in the transparent padding (a see-through seam line) */
    Glyph* g = e->g; g->yoff = 0; g->w = w; g->h = h;
    float ua = e->ou + (float)l->x * e->ku, ub = ua + l->w * e->ku, va = e->ov + (float)l->y * e->kv, vb = va + l->h * e->kv;
    if (inset) { ua += 0.5f * e->ku; vb -= 0.5f * e->kv; }
    g->u0 = fh ? ub : ua; g->u1 = fh ? ua : ub; g->v0 = fv ? vb : va; g->v1 = fv ? va : vb;
    ((draw_t)(e->b + DRAW))(REF, 0xffffffu | (e->a << 24), x, y);
}
static void wheel(Env* e) {
    u64 b = e->b; Wheel* w = (Wheel*)(b + WH);
    float W = *(volatile float*)(b + A_RW), H = *(volatile float*)(b + A_RH);
    const Layer* ring = 0; const Layer* wedge[3]; u32 nw = 0;
    { const Layer* l = (const Layer*)(b + cfg_table); for (u32 i = 0; i < cfg_count; i++, l++) if (l->show == 7) { if (!ring) ring = l; else if (nw < 3) wedge[nw++] = l; } }
    int bad = !ring || nw < 3 || *(volatile u8*)(b + IN_VEHICLE) || *(volatile u8*)(b + A_PAUSE) || !(W > 200.0f && H > 200.0f);
    const volatile u8* act = (const volatile u8*)(b + F_ACT);
    if (bad) { if (w->open) wclose(w, b, -1); w->t0 = 0; w->sel = 4; return; }
    float cx = W * 0.5f, cy = H * 0.5f, D = H * 0.66f, R = D * 0.5f;
    if (!w->open) {
        int f = -1;
        for (int i = 0; i < 20; i++) {
            if (!act[i]) continue;
            int sx = *(volatile int*)(b + F_SX + 4 * i), sy = *(volatile int*)(b + F_SY + 4 * i);
            int px = *(volatile int*)(b + F_CX + 4 * i), py = *(volatile int*)(b + F_CY + 4 * i);
            float dx = (float)(px - sx), dy = (float)(py - sy);
            if ((float)sx >= W * 0.75f && (float)sy <= H * 0.28f && dx * dx + dy * dy < 3600.0f) { f = i; break; }
        }
        if (f < 0) { w->t0 = 0; w->sel = 5; return; }
        u64 t = now_us(); w->sel = 1;
        if (!w->t0) { w->t0 = t; return; }
        if (t - w->t0 < HOLD_WHEEL_US) return;
        u64 p = wped(w); if (!p) { w->sel = 2; return; }
        int n = 0;
        for (int i = 0; i < 12 && n < 8; i++) {
            int am = ((i2_t)(b + AMMO_FN))(p, WTAB[i]);
            if (am != 0) { w->ids[n] = i; w->ammo[n] = am; n++; }   /* ids[] holds the WTAB index */
        }
        if (n < 2) { w->n = n; w->sel = 3; return; }
        w->n = n; w->ped = p; w->open = 1; w->fing = f; w->sel = -1;
    }
    int f = w->fing;
    if (f < 0 || f > 19 || !act[f]) { int s = w->sel; int id = (s >= 0 && s < w->n) ? WTAB[w->ids[s]] : -1; wclose(w, b, id); *(volatile int*)(b + A_TX) = -1; return; }
    float dx = (float)*(volatile int*)(b + F_CX + 4 * f) - cx, dy = (float)*(volatile int*)(b + F_CY + 4 * f) - cy;
    float ax = dx < 0 ? -dx : dx, ay = dy < 0 ? -dy : dy; int sel = -1;
    if (dx * dx + dy * dy > R * R * 0.04f) {   /* octant of the finger around the centre; slot 0 is at the top, clockwise */
        if (ay > 2.4142f * ax) sel = dy < 0 ? 0 : 4;
        else if (ay < 0.4142f * ax) sel = dx > 0 ? 2 : 6;
        else sel = dx > 0 ? (dy < 0 ? 1 : 3) : (dy > 0 ? 5 : 7);
        if (sel >= w->n) sel = -1;
    }
    w->sel = sel;
    /* ring = top-right quarter sprite drawn 4 times (mirrored); wedges: 3 sprites (slot 0, 1, 2) mirrored for the other slots. Sprite space = ring sprite px (2 * quarter). */
    float Sz = 2.0f * (float)ring->w, sc = D / Sz, qw = (float)ring->w * sc, qh = (float)ring->h * sc;
    blit(e, ring, cx, cy - qh, qw, qh, 0, 0, 1); blit(e, ring, cx - qw, cy - qh, qw, qh, 1, 0, 1);
    blit(e, ring, cx, cy, qw, qh, 0, 1, 1); blit(e, ring, cx - qw, cy, qw, qh, 1, 1, 1);
    if (sel >= 0) {
        static const unsigned char WB[8] = {0, 1, 2, 1, 0, 1, 2, 1}, WFH[8] = {0, 0, 0, 0, 0, 1, 1, 1}, WFV[8] = {0, 0, 0, 1, 1, 1, 0, 0};
        const Layer* wl = wedge[WB[sel]]; float ww = (float)wl->w, wh = (float)wl->h;
        float sx = WFH[sel] ? Sz - wl->dx - ww : wl->dx, sy = WFV[sel] ? Sz - wl->dy - wh : wl->dy;
        blit(e, wl, cx - R + sx * sc, cy - R + sy * sc, ww * sc, wh * sc, WFH[sel], WFV[sel], 0);
    }
    float rm = R * 0.697f, isz = R * 0.30f;
    for (int k = 0; k < w->n; k++) {
        u32 gid = WICON[w->ids[k]];
        float gw = ((gdim_t)(b + GW_FN))(gid), gh = ((gdim_t)(b + GH_FN))(gid);
        if (!(gw > 1.0f && gh > 1.0f)) { gw = 64.0f; gh = 64.0f; }
        float m = gw > gh ? gw : gh, k2 = isz / m, ww = gw * k2, hh = gh * k2;
        float x = cx + UX[k] * rm - ww * 0.5f, y = cy + UY[k] * rm - hh * 0.5f;
        ((scg_t)(b + GLYPH_SC))(gid, k == sel ? 0xffffffffu : 0xccffffffu, x, y, x + ww, y + hh);
    }
    /* centre: name and ammo of the selected slot (or the held weapon's slot when none is selected) */
    int ci = sel >= 0 ? sel : -1;
    if (ci < 0) { int held = -1; if (wread(w, (const void*)(w->ped + 0x604), &held, 4)) for (int k = 0; k < w->n; k++) if (WTAB[w->ids[k]] == held) ci = k; }
    if (ci >= 0) {
        const char* nm = ((str_t)(b + STR_FN))(WNAME[w->ids[ci]]);
        if (nm) {
            float tw = ((meas_t)(b + MEAS_FN))(0, nm, 0);
            ((text_t)(b + TEXT_FN))(0, nm, 0xffffffffu, 0, cx - tw * 0.5f, cy - R * 0.14f);
        }
        if (WTAB[w->ids[ci]] != 0) {
            char buf[16]; itoa_(buf, w->ammo[ci]);
            float tw = ((meas_t)(b + MEAS_FN))(0, buf, 0);
            ((text_t)(b + TEXT_FN))(0, buf, 0xff4488ddu, 0, cx - tw * 0.5f, cy + R * 0.04f);   /* stock orange, abgr */
        }
    }
}

/* ---- draw trace readout (diagnostic; the table at TRC is only filled by a build with P3_TRACE=1, tools/trace/trace.c: draws made while the pause screen is open) ---- */
#define TRC 0x537e700ul
typedef struct { u32 off; unsigned short hits; unsigned char kind, pad; short x, y, x2, y2; char s[12]; } TEnt;
typedef struct { u32 n, tot, paused, pad; TEnt e[46]; } TTrc;
static int hexs(char* o, u64 v) { int n = 0, k = 0; char t[16]; if (!v) t[n++] = '0'; while (v) { t[n++] = "0123456789abcdef"[v & 15]; v >>= 4; } while (n) o[k++] = t[--n]; return k; }
static void trace_show(u64 b) {
    TTrc* t = (TTrc*)(b + TRC); u32 n = t->n;
    float W = *(volatile float*)(b + A_RW), H = *(volatile float*)(b + A_RH);
    int vehicle = *(volatile u8*)(b + IN_VEHICLE);
    if (t->pad == 1 && !vehicle) return;             /* a table from the vehicle trace mode is only shown in the vehicle */
    if (t->pad == 1) { if (!(W > 200.0f && H > 200.0f)) return; goto show; }
    t->paused = 0;                                   /* the on-foot HUD is drawn again: the pause screen is closed, the next "Resume" starts a new table */
    if (!n || n > 46 || !(W > 200.0f && H > 200.0f)) return;
show:
    if (n > 46) return;
    for (u32 i = 0; i < n; i++) {
        const TEnt* e = &t->e[i]; char buf[64]; int k = 0;
        buf[k++] = "TGSFHPL?"[e->kind & 7]; buf[k++] = ' '; k += hexs(buf + k, e->off); buf[k++] = ' ';
        k += itoa_(buf + k, (int)e->x); buf[k++] = ','; k += itoa_(buf + k, (int)e->y);
        buf[k++] = ' '; for (int j = 0; j < 11 && e->s[j]; j++) buf[k++] = e->s[j];
        buf[k++] = ' '; buf[k++] = 'x'; k += itoa_(buf + k, (int)e->hits); buf[k] = 0;
        float x = W * (0.02f + 0.325f * (float)(i / 16)), y = H * 0.12f + (float)(i % 16) * H * 0.034f;
        ((text_t)(b + TEXT_FN))(0, buf, 0xff00ffffu, 0, x, y);
    }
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
    float frac = 0, fade = 0, vfrac = -1.0f; int hp = health(&frac, &fade, &vfrac);
    const Layer* hfr = 0; const Layer* vfr = 0;                         /* vehicle bar: its frame layer (show 8) sits below the health frame (show 6); the vehicle fill is the health fill layer moved down by the same step */
    { const Layer* q = (const Layer*)(b + cfg_table); for (u32 i = 0; i < cfg_count; i++, q++) { if (q->show == 6 && !hfr) hfr = q; if (q->show == 8 && !vfr) vfr = q; } }
    float vstep = (hfr && vfr) ? vfr->dy - hfr->dy : 0.0f;
    for (u32 i = 0; i < cfg_count; i++, l++) {
        if (l->show == 7) continue;              /* weapon wheel sprites: drawn by wheel() */
        if (l->show >= 5) {                      /* health bar: 5 = fill (cropped to the health fraction), 6 = frame, 8 = vehicle frame (drawn with the vehicle's own health while driving) */
            if (l->show == 8) {
                if (!(vfr && vfr == l) || vfrac < 0.0f) continue;
                g->yoff = 0; g->w = l->w * kx; g->h = l->h * ky;
                g->u0 = ou + (float)l->x * ku; g->u1 = g->u0 + l->w * ku;
                g->v0 = ov + (float)l->y * kv; g->v1 = g->v0 + l->h * kv;
                ((draw_t)(b + DRAW))(REF, l->rgb | (a << 24), px + l->dx * s.w, py + l->dy * s.h);
                continue;
            }
            if (l->show == 5 && vfr && vfrac > 0.0f) {      /* vehicle fill under the vehicle frame: same fill sprite, below the health bar, vehicle colour */
                float f = vfrac > 1.0f ? 1.0f : vfrac;
                g->yoff = 0; g->w = l->w * kx * f; g->h = l->h * ky;
                g->u0 = ou + (float)l->x * ku; g->u1 = g->u0 + l->w * ku * f;
                g->v0 = ov + (float)l->y * kv; g->v1 = g->v0 + l->h * kv;
                ((draw_t)(b + DRAW))(REF, VFILL | (a << 24), px + l->dx * s.w, py + (l->dy + vstep) * s.h);
            }
            if (!hp || (l->show == 5 && !(frac > 0))) continue;
            float f = l->show == 5 ? frac : 1.0f;
            if (f > 1.0f) f = 1.0f;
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
    { Env e = { b, g, ou, ov, ku, kv, a }; wheel(&e); }
    trace_show(b);
    *g = s;
}
void __attribute__((section(".text.first"), used)) hook_a(u32 id, u32 col, float x, float y, float z, float w) {
    ((site_t)(base() + cfg_prev_a))(id, col, x, y, z, w); images(col, x, y);
}
void __attribute__((used)) hook_b(u32 id, u32 col, float x, float y, float z, float w) {
    ((site_t)(base() + cfg_prev_b))(id, col, x, y, z, w); images(col, x, y);
}

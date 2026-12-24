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

/* LOG button (show 5): records every frame time to /storage/emulated/0/Download/P3Lag_<time>.csv until tapped again. */
typedef struct { long sec, nsec; } Time;
typedef struct { u64 last, start; void* file; u32 n; } Log;
#define LOG 0x537ec58ul /* unused zero-initialised words in the patch_menu .bss page */
#define P_SNPRINTF 0x5b5600ul
#define P_CLOCK 0x5b5650ul
#define P_FOPEN 0x5b57e0ul
#define P_FCLOSE 0x5b5800ul
#define P_FWRITE 0x5b5a70ul
#define P_FFLUSH 0x5b5b00ul
#define FN(type, addr) ((type)(base() + (addr)))
static u64 now_us(int clock) { Time t; FN(int (*)(int, Time*), P_CLOCK)(clock, &t); return (u64)t.sec * 1000000 + t.nsec / 1000; }

static void log_frame(u32 vehicle) {
    Log* g = (Log*)(base() + LOG); if (!g->file) return;
    u64 t = now_us(1), dt = t - g->last; if (dt < 2000) return;      /* second draw of the same frame */
    g->last = t; char line[64];
    int len = FN(int (*)(char*, u64, const char*, ...), P_SNPRINTF)(line, sizeof line, "%llu,%llu.%llu,%u\n",
        (t - g->start) / 1000, dt / 1000, dt / 100 % 10, vehicle);
    FN(u64 (*)(const void*, u64, u64, void*), P_FWRITE)(line, 1, len, g->file);
    if (++g->n % 60 == 0) FN(int (*)(void*), P_FFLUSH)(g->file);
}
static void log_toggle(void) {
    Log* g = (Log*)(base() + LOG);
    if (g->file) { FN(int (*)(void*), P_FCLOSE)(g->file); g->file = 0; return; }
    char path[96];
    FN(int (*)(char*, u64, const char*, ...), P_SNPRINTF)(path, sizeof path, "/storage/emulated/0/Download/P3Lag_%llu.csv", now_us(0) / 1000000);
    g->file = FN(void* (*)(const char*, const char*), P_FOPEN)(path, "w"); if (!g->file) return;   /* button stays white */
    FN(u64 (*)(const void*, u64, u64, void*), P_FWRITE)("ms,frame_ms,in_vehicle\n", 1, 23, g->file);
    g->start = g->last = now_us(1); g->n = 0;
}

static void images(u32 col, float px, float py) {
    u64 b = base(); Glyph* g = (Glyph*)(b + TABLE) + REF; Glyph s = *g;
    if (!(s.w > 0) || !(s.h > 0)) return;
    float su = (s.u1 - s.u0) / cfg_rw, sv = (s.v1 - s.v0) / cfg_rh, kx = s.w / cfg_rw, ky = s.h / cfg_rh;
    u32 state = *(volatile u8*)(b + IN_VEHICLE) ? 2 : 1, a = col >> 24;
    const Layer* l = (const Layer*)(b + cfg_table);
    log_frame(state == 2);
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
        if (l->show == 5) {                      /* LOG button under the pause button: white = off, red = recording */
            g->yoff = 0; g->w = l->w * kx; g->h = l->h * ky;
            g->u0 = s.u0 + ((int)l->x - (int)cfg_rx) * su; g->u1 = g->u0 + l->w * su;
            g->v0 = s.v0 + ((int)l->y - (int)cfg_ry) * sv; g->v1 = g->v0 + l->h * sv;
            float x = px + l->dx * s.w, y = py + l->dy * s.h;
            float w = FN(float (*)(u32), 0x24f6b4)(REF), h = FN(float (*)(u32), 0x24f6d8)(REF);
            u32* tap = *(u32**)(b + 0x5cc870);
            if (*tap && (FN(int (*)(int, int, int, int), 0x205728)((int)(x - w / 2), (int)(y - h / 2), (int)w, (int)h) & 255)) {
                FN(void (*)(int, int), 0x1caa50)(0x20, 0xac44); *tap = 0; log_toggle();
            }
            u32 rgb = ((Log*)(b + LOG))->file ? 0x000000FF : 0x00FFFFFF;
            ((draw_t)(b + DRAW))(REF, rgb | (a << 24), x, y);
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

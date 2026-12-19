/* Radio panel for Payback 3 v3.0.4 (libpayback3.so, arm64). Freestanding, position independent (-mcmodel=tiny).
 * Entry radio_ui_hook replaces the `bl 0x325d54` (gameplay render, returns the loop-continue flag) at 0x327e2c inside the
 *   per-frame game loop 0x327ad0: while the pause screen is not up (byte 0x2f52745 == 0; 0x1f6d00 is the PAUSE screen draw)
 *   it reads taps, draws the panel, then runs the original 0x325d54 and returns its result. Every game address below was
 *   read from the base lib (static analysis, untested in game):
 *   VTX 0x24ce30  push one UI vertex   (w0 colour, s0 x, s1 y, s2 u, s3 v); int16 x/y/u*32767/v*32767, 6 per quad (A,B,C,B,D,C)
 *   TEXT 0x22d6bc draw text            (w0 layer 0/1, x1 string, w2 ARGB, w3 flags, s0 x, s1 y); flags low nibble 0 left / 1 centre / 2 right, 0x10 upper-case
 *   MEAS 0x22cf0c text width           (w0 layer, x1 string, w2 flags) -> s0
 *   TX/TY 0x5d4760/64 tap position (UI units, -1 = none, cleared by the game ~2 frames after a tap)
 *   RW/RH 0x2ac3eb8/ec render size
 *   music: names char*[] 0x2d70820 (+8 per entry, filename without the NNNNNN_ prefix), count 0x2d70b40, state 0x2d70b44
 *          (4..8 = radio station), TRACK[state] 0x2d70b60, POS[state] 0x2d70ba8, stream slot 0x2d70810, STOP 0x1baf44
 */
typedef unsigned int u32;
typedef int i32;
typedef unsigned long u64;

#define SPR(n) static const Spr n
typedef struct { i32 x, y, w, h, c; } Spr;

#define GAME_FN 0x325d54u
#define A_PAUSE 0x2f52745u
#define VTX_FN 0x24ce30u
#define TEXT_FN 0x22d6bcu
#define MEAS_FN 0x22cf0cu
#define STOP_FN 0x1baf44u
#define A_TX 0x5d4760u
#define A_TY 0x5d4764u
#define A_RW 0x2ac3eb8u
#define A_RH 0x2ac3ebcu
#define A_NAMES 0x2d70820u
#define A_COUNT 0x2d70b40u
#define A_STATE 0x2d70b44u
#define A_TRACK 0x2d70b60u
#define A_POS 0x2d70ba8u
#define A_STREAM 0x2d70810u
#define A_ST 0x537c3d8u          /* patch_menu bss zero page (0x537bed8) + 0x500 */

#define LAYER 0
#define TXT_H 26.0f              /* assumed text height in design px, used to centre text vertically */
#define DESIGN_H 941.0f
#define ATLAS 2048.0f
#define PW 940.0f
#define PH 456.0f
#define PTOP 241.0f
#define ROWS 5
#define ROW_H 48.0f
#define ROW_STEP 54.0f
#define LIST_Y 164.0f
#define LIST_X 28.0f
#define LIST_W 824.0f

#include "sprites.h"

static const Spr s_panel_fill = SP_panel_fill, s_panel_ring = SP_panel_ring, s_row_fill = SP_row_fill, s_row_ring = SP_row_ring,
                 s_pill_fill = SP_pill_fill, s_pill_ring = SP_pill_ring, s_prev = SP_prev, s_next = SP_next, s_play = SP_play,
                 s_close = SP_close, s_note = SP_note, s_dot = SP_dot, s_radio = SP_radio;

typedef struct { u32 init; float anim; i32 want; i32 top; i32 lastcur; } State;

/* colour byte order switches, patched into the blob by patch_radio_ui.py (P3_RADIO_SWAPV / P3_RADIO_SWAPT) */
const volatile u32 cfg_swapv = 0;
const volatile u32 cfg_swapt = 0;
/* link-time vaddr of this blob inside the lib (patched by patch_radio_ui.py); every game address above is lib-relative,
   the runtime address is (runtime address of radio_ui_hook) - cfg_vaddr + address */
const volatile u32 cfg_vaddr = 0;

int radio_ui_hook(void);
static u64 libbase(void) { return (u64)(void*)radio_ui_hook - (u64)cfg_vaddr; }
#define RDF(a) (*(volatile float*)(libbase() + (a)))
#define RDI(a) (*(volatile i32*)(libbase() + (a)))
#define RDU(a) (*(volatile u32*)(libbase() + (a)))
#define ST ((volatile State*)(libbase() + A_ST))

typedef void (*vtx_t)(u32, float, float, float, float);
typedef void (*text_t)(i32, const char*, u32, i32, float, float);
typedef float (*meas_t)(i32, const char*, u32);
typedef void (*stop_t)(void*);
typedef int (*game_t)(void);
#define VTX ((vtx_t)(libbase() + VTX_FN))
#define TEXT ((text_t)(libbase() + TEXT_FN))
#define MEAS ((meas_t)(libbase() + MEAS_FN))

static u32 vcol(u32 a, u32 r, u32 g, u32 b) { return cfg_swapv ? ((a << 24) | (r << 16) | (g << 8) | b) : ((a << 24) | (b << 16) | (g << 8) | r); }
static u32 tcol(u32 a, u32 r, u32 g, u32 b) { return cfg_swapt ? ((a << 24) | (b << 16) | (g << 8) | r) : ((a << 24) | (r << 16) | (g << 8) | b); }
static float rnd(float v) { return (float)(i32)(v + 0.5f); }

static void quad(u32 c, float x0, float y0, float x1, float y1, float ua, float va, float ub, float vb, float uc, float vc, float ud, float vd) {
    /* corners: A top-left, B top-right, C bottom-left, D bottom-right with their own UVs */
    VTX(c, x0, y0, ua, va); VTX(c, x1, y0, ub, vb); VTX(c, x0, y1, uc, vc);
    VTX(c, x1, y0, ub, vb); VTX(c, x1, y1, ud, vd); VTX(c, x0, y1, uc, vc);
}

static void sprite(const Spr* s, u32 c, float x, float y, float w, float h, i32 rot) {
    float u0 = s->x / ATLAS, v0 = s->y / ATLAS, u1 = (s->x + s->w) / ATLAS, v1 = (s->y + s->h) / ATLAS;
    x = rnd(x); y = rnd(y); w = rnd(w); h = rnd(h);
    if (rot == 0) quad(c, x, y, x + w, y + h, u0, v0, u1, v0, u0, v1, u1, v1);
    else if (rot == 1) quad(c, x, y, x + w, y + h, u1, v0, u1, v1, u0, v0, u0, v1);      /* counter-clockwise 90 */
    else quad(c, x, y, x + w, y + h, u0, v1, u0, v0, u1, v1, u1, v0);                   /* clockwise 90 */
}

static void solid(u32 c, float x, float y, float w, float h) {
    const Spr* s = &s_panel_fill;
    float u = (s->x + s->c + 0.5f) / ATLAS, v = (s->y + s->c + 0.5f) / ATLAS;
    x = rnd(x); y = rnd(y); w = rnd(w); h = rnd(h);
    quad(c, x, y, x + w, y + h, u, v, u, v, u, v, u, v);
}

static void slice9(const Spr* s, u32 col, float x, float y, float w, float h, float sc) {
    float cd = s->c * sc, hh = h * 0.5f, hw = w * 0.5f;
    if (cd > hh) cd = hh;
    if (cd > hw) cd = hw;
    float xs[4], ys[4], us[4], vs[4];
    xs[0] = rnd(x); xs[1] = rnd(x + cd); xs[2] = rnd(x + w - cd); xs[3] = rnd(x + w);
    ys[0] = rnd(y); ys[1] = rnd(y + cd); ys[2] = rnd(y + h - cd); ys[3] = rnd(y + h);
    us[0] = s->x / ATLAS; us[1] = (s->x + s->c) / ATLAS; us[2] = (s->x + s->c + 1) / ATLAS; us[3] = (s->x + 2 * s->c + 1) / ATLAS;
    vs[0] = s->y / ATLAS; vs[1] = (s->y + s->c) / ATLAS; vs[2] = (s->y + s->c + 1) / ATLAS; vs[3] = (s->y + 2 * s->c + 1) / ATLAS;
    float uc = (s->x + s->c + 0.5f) / ATLAS, vc = (s->y + s->c + 0.5f) / ATLAS;
    for (i32 j = 0; j < 3; j++) {
        float va = vs[j], vb = vs[j + 1];
        if (j == 1) va = vb = vc;
        for (i32 i = 0; i < 3; i++) {
            float ua = us[i], ub = us[i + 1];
            if (i == 1) ua = ub = uc;
            quad(col, xs[i], ys[j], xs[i + 1], ys[j + 1], ua, va, ub, va, ua, vb, ub, vb);
        }
    }
}

typedef struct { float k, left, top, W, H; } Lay;

static void layout(Lay* l, float W, float H) {
    float k = H / DESIGN_H;
    if (PW * k > W * 0.96f) k = W * 0.96f / PW;
    l->k = k; l->W = W; l->H = H;
    l->left = rnd((W - PW * k) * 0.5f);
    float top = PTOP * k;
    if (top + PH * k > H * 0.985f) top = H * 0.985f - PH * k;
    l->top = top;
}

static i32 apply_pick(u32 idx) {
    u32 n = (u32)RDI(A_COUNT);
    if (idx >= n) return 0;
    u32 st = (u32)RDI(A_STATE);
    if (st - 4u >= 5u) return 0;
    RDU(A_TRACK + 4u * st) = idx;
    RDU(A_POS + 4u * st) = 0;
    ((stop_t)(libbase() + STOP_FN))((void*)(libbase() + A_STREAM));
    return 1;
}

static i32 song_count(void) { i32 n = RDI(A_COUNT); return n < 0 ? 0 : (n > 100 ? 100 : n); }
static const char* song_name(i32 i) { return *(const char* volatile*)(libbase() + A_NAMES + 8u * (u32)i); }

static void fit_name(char* dst, const char* src, float maxw, i32 layer) {
    i32 n = 0;
    if (!src) { dst[0] = 0; return; }
    while (src[n] && n < 90) { dst[n] = src[n]; n++; }
    if (n > 4 && dst[n - 4] == '.' && (dst[n - 3] | 32) == 'a' && (dst[n - 2] | 32) == 'm' && (dst[n - 1] | 32) == 'a') n -= 4;
    dst[n] = 0;
    i32 cut = 0;
    while (n > 4 && MEAS(layer, dst, 0) > maxw) { n--; dst[n] = 0; cut = 1; }
    if (cut) { dst[n - 1] = '.'; dst[n - 2] = '.'; }
}

static float ease(float a) { return a * a * (3.0f - 2.0f * a); }

static void inside_pick(const Lay* l, float rx, float ry, i32 active, i32 cur, i32 n, volatile State* s) {
    float k = l->k;
    float px = (rx - l->left) / k, py = (ry - l->top) / k;
    if (px < 0 || py < 0 || px > PW || py > PH) return;
    if (s->anim < 0.97f) return;
    float dx, dy;
    dx = px - (PW - 44.0f); dy = py - 36.0f;
    if (dx > -30 && dx < 30 && dy > -30 && dy < 30) { s->want = 0; return; }
    if (py > 90.0f && py < 150.0f && n > 0) {
        i32 target = -1;
        if (px > 600 && px < 680) target = (cur <= 0) ? n - 1 : cur - 1;
        else if (px > 695 && px < 765) target = cur < 0 ? 0 : cur;
        else if (px > 780 && px < 860) target = (cur < 0 || cur + 1 >= n) ? 0 : cur + 1;
        if (target >= 0 && active) apply_pick((u32)target);
        return;
    }
    if (px > 866.0f && px < 914.0f) {
        if (py > LIST_Y && py < LIST_Y + 50.0f) { if (s->top > 0) s->top--; return; }
        if (py > LIST_Y + ROWS * ROW_STEP - 56.0f && py < LIST_Y + ROWS * ROW_STEP) { if (s->top + ROWS < n) s->top++; return; }
    }
    if (px > LIST_X && px < LIST_X + LIST_W && py > LIST_Y && py < LIST_Y + ROWS * ROW_STEP) {
        i32 r = (i32)((py - LIST_Y) / ROW_STEP);
        i32 idx = s->top + r;
        if (r >= 0 && r < ROWS && idx < n && active) apply_pick((u32)idx);
    }
}

static void draw_text(const char* t, u32 col, i32 flags, float x, float cy, const Lay* l) {
    TEXT(LAYER, t, col, flags, rnd(x), rnd(cy - TXT_H * 0.5f * l->k));
}

static void draw_panel(const Lay* l, float e, i32 active, i32 cur, i32 n, volatile State* s) {
    float k = l->k;
    float slide = (1.0f - e) * (l->H - l->top + 8.0f * k);
    float ox = l->left, oy = l->top + slide;
    u32 white = vcol(255, 255, 255, 255);
    slice9(&s_panel_fill, vcol(238, 20, 21, 25), ox, oy, PW * k, PH * k, 2.0f * k);
    slice9(&s_panel_ring, vcol(235, 255, 255, 255), ox, oy, PW * k, PH * k, 2.0f * k);
    sprite(&s_radio, white, ox + 34 * k, oy + 14 * k, 56 * k, 47 * k, 0);
    solid(vcol(150, 120, 122, 128), ox + 106 * k, oy + 16 * k, 2 * k, 40 * k);
    draw_text("RADIO", tcol(255, 255, 255, 255), 0x10, ox + 128 * k, oy + 36 * k, l);
    float pxl = ox + (PW - 262.0f) * k, pyl = oy + 14 * k;
    u32 pc = active ? vcol(255, 30, 215, 96) : vcol(255, 120, 122, 128);
    slice9(&s_pill_fill, vcol(255, 26, 27, 30), pxl, pyl, 150 * k, 44 * k, 0.75f * k);
    slice9(&s_pill_ring, pc, pxl, pyl, 150 * k, 44 * k, 0.75f * k);
    sprite(&s_dot, pc, pxl + 150 * k - 40 * k, pyl + 11 * k, 22 * k, 22 * k, 0);
    draw_text(active ? "ON" : "OFF", active ? tcol(255, 30, 215, 96) : tcol(255, 160, 162, 168), 0, pxl + 24 * k, pyl + 22 * k, l);
    sprite(&s_close, white, ox + (PW - 44.0f - 19.0f) * k, oy + 17 * k, 38 * k, 38 * k, 0);
    solid(vcol(130, 120, 122, 128), ox + 24 * k, oy + 74 * k, (PW - 48.0f) * k, 2 * k);

    char buf[96];
    if (active && cur >= 0 && cur < n) fit_name(buf, song_name(cur), 520.0f * k, LAYER);
    else { buf[0] = 'N'; buf[1] = 'o'; buf[2] = ' '; buf[3] = 's'; buf[4] = 't'; buf[5] = 'a'; buf[6] = 't'; buf[7] = 'i'; buf[8] = 'o'; buf[9] = 'n'; buf[10] = 0; }
    draw_text(buf, tcol(255, 255, 255, 255), 0, ox + 40 * k, oy + 118 * k, l);
    slice9(&s_pill_ring, vcol(255, 255, 255, 255), ox + 698.0f * k, oy + 88.0f * k, 64.0f * k, 64.0f * k, 2.0f * k);
    sprite(&s_prev, white, ox + (640.0f - 20.0f) * k, oy + (120.0f - 21.0f) * k, 40 * k, 42 * k, 0);
    sprite(&s_play, white, ox + (730.0f - 13.0f) * k, oy + (120.0f - 16.0f) * k, 28 * k, 32 * k, 0);
    sprite(&s_next, white, ox + (820.0f - 20.0f) * k, oy + (120.0f - 21.0f) * k, 40 * k, 42 * k, 0);

    for (i32 r = 0; r < ROWS; r++) {
        i32 idx = s->top + r;
        if (idx >= n) break;
        float ry = oy + (LIST_Y + r * ROW_STEP) * k, rx = ox + LIST_X * k;
        i32 sel = (active && idx == cur);
        slice9(&s_row_fill, vcol(240, 30, 31, 35), rx, ry, LIST_W * k, ROW_H * k, 0.64f * k);
        slice9(&s_row_ring, sel ? vcol(255, 248, 115, 2) : vcol(150, 255, 255, 255), rx, ry, LIST_W * k, ROW_H * k, 0.64f * k);
        if (sel) sprite(&s_note, vcol(255, 248, 115, 2), rx + 18 * k, ry + 12 * k, 24 * k, 27 * k, 0);
        fit_name(buf, song_name(idx), (LIST_W - 96.0f) * k, LAYER);
        draw_text(buf, tcol(255, 255, 255, 255), 0, rx + 62 * k, ry + ROW_H * 0.5f * k, l);
    }
    u32 cu = s->top > 0 ? vcol(255, 255, 255, 255) : vcol(90, 255, 255, 255);
    u32 cd = (s->top + ROWS < n) ? vcol(255, 255, 255, 255) : vcol(90, 255, 255, 255);
    sprite(&s_play, cu, ox + 877 * k, oy + (LIST_Y + 8.0f) * k, 26 * k, 30 * k, 1);
    sprite(&s_play, cd, ox + 877 * k, oy + (LIST_Y + ROWS * ROW_STEP - 6.0f - 38.0f) * k, 26 * k, 30 * k, 2);
}

static void draw_button(const Lay* l) {
    float k = l->k;
    float w = 110 * k, h = 46 * k, x = rnd((l->W - w) * 0.5f), y = 16 * k;
    slice9(&s_pill_fill, vcol(225, 20, 21, 25), x, y, w, h, 0.75f * k);
    slice9(&s_pill_ring, vcol(230, 255, 255, 255), x, y, w, h, 0.75f * k);
    sprite(&s_radio, vcol(255, 255, 255, 255), x + (w - 40 * k) * 0.5f, y + 8 * k, 40 * k, 33 * k, 0);
}

int __attribute__((section(".text.radio_ui_hook"))) radio_ui_hook(void) {
    volatile State* s = ST;
    game_t game = (game_t)(libbase() + GAME_FN);
    float W = RDF(A_RW), H = RDF(A_RH);
    if (*(volatile unsigned char*)(libbase() + A_PAUSE) || !(W > 200.0f && H > 200.0f)) return game();
    Lay l;
    layout(&l, W, H);
    i32 st = RDI(A_STATE);
    i32 active = ((u32)(st - 4) < 5u);
    i32 n = song_count();
    i32 cur = -1;
    if (active) { cur = (i32)RDU(A_TRACK + 4u * (u32)st); if (cur >= n) cur = -1; }
    if (!s->init) { s->init = 1; s->anim = 0.0f; s->want = 0; s->top = 0; s->lastcur = -1; }
    i32 tx = RDI(A_TX);
    if (tx >= 0) {
        float rx = (float)tx, ry = (float)RDI(A_TY);
        if (s->want || s->anim > 0.0f) {
            float px = (rx - l.left) / l.k, py = (ry - l.top) / l.k;
            if (px >= 0 && py >= 0 && px <= PW && py <= PH) { inside_pick(&l, rx, ry, active, cur, n, s); RDI(A_TX) = -1; }
        } else if (active) {
            float w = 110 * l.k, h = 46 * l.k, x = (l.W - w) * 0.5f, y = 16 * l.k;
            if (rx >= x - 10 && rx <= x + w + 10 && ry >= y - 10 && ry <= y + h + 10) { s->want = 1; RDI(A_TX) = -1; s->lastcur = -2; }
        }
    }
    if (s->want) { s->anim += 0.075f; if (s->anim > 1.0f) s->anim = 1.0f; }
    else { s->anim -= 0.075f; if (s->anim < 0.0f) s->anim = 0.0f; }
    if (s->lastcur != cur) {
        s->lastcur = cur;
        if (cur >= 0) {
            if (cur < s->top) s->top = cur;
            else if (cur >= s->top + ROWS) s->top = cur - ROWS + 1;
        }
    }
    if (s->top > n - ROWS) s->top = n - ROWS;
    if (s->top < 0) s->top = 0;
    float a = s->anim;
    if (a > 0.0f) draw_panel(&l, ease(a), active, cur, n, s);
    else if (active) draw_button(&l);
    return game();
}

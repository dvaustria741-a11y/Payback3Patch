/* Radio panel for Payback 3 v3.0.4 (libpayback3.so, arm64). Freestanding, position independent (-mcmodel=tiny).
 * Drawn with the game's own filled-rect and text functions (no atlas sprites), from the same place the AdarshMPro mod draws:
 *   radio_ui_hook  replaces `bl 0x20bf7c` at 0x2135c8 (vehicle HUD draw, x0 = the player's vehicle). Runs the original, then draws.
 *   radio_ui_tap   replaces `bl 0x1c3580` (next station) at 0x20b140 in the stock radio HUD button: toggles the panel, station unchanged.
 *   radio_ui_tick  replaces `bl 0x325d54` at 0x327e2c in the frame loop: frame counter only, closes the panel after leaving the vehicle.
 * Game functions (lib-relative):
 *   FILL 0x2504a0 filled rect   (w0 colour ABGR, s0 x0, s1 y0, s2 x1, s3 y1)
 *   TEXT 0x22d6bc draw text     (w0 layer, x1 string, w2 colour, w3 flags, s0 x, s1 y); flags low nibble 0 left / 1 centre / 2 right, 0x10 upper-case
 *   MEAS 0x22cf0c text width    (w0 layer, x1 string, w2 flags) -> s0
 *   NEXT 0x1c3580 next station  (w0 current station byte) -> w0 new byte; CLICK 0x1c91e0 (0x20, 0xac44) click sound
 *   TX/TY 0x5d4760/64 tap position (-1 = none), RW/RH 0x2ac3eb8/ec render size, vehicle+0x7ff = radio station byte (0..4, 5 = off)
 *   music: names char*[] 0x2d70820 (+8 each), count 0x2d70b40, state 0x2d70b44 (4..8 = station), TRACK[state] 0x2d70b60, POS[state] 0x2d70ba8,
 *          stream slot 0x2d70810, STOP 0x1baf44
 */
typedef unsigned int u32;
typedef int i32;
typedef unsigned long u64;
typedef unsigned char u8;

#define HUD_FN 0x20bf7cu
#define GAME_FN 0x325d54u
#define A_PAUSE 0x2f52745u
#define FILL_FN 0x2504a0u
#define TEXT_FN 0x22d6bcu
#define MEAS_FN 0x22cf0cu
#define STOP_FN 0x1baf44u
#define NEXT_FN 0x1c3580u
#define CLICK_FN 0x1c91e0u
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
#define A_NAMETIMER 0x2f426a4u
#define A_ST 0x537c3d8u          /* patch_menu bss zero page (0x537bed8) + 0x500 */

#define LAYER 0
#define TXT_H 28.0f              /* assumed text height in design px, used to centre text vertically */
#define DESIGN_H 941.0f
#define PW 940.0f
#define PH 456.0f
#define PTOP 215.0f
#define ROWS 5
#define ROW_H 38.0f
#define ROW_STEP 44.0f
#define LIST_Y 226.0f
#define LIST_X 28.0f
#define LIST_W 818.0f

typedef struct { u32 init; float anim; i32 want; i32 top; i32 lastcur; u32 frame; u32 lastdraw; u32 pad; u64 veh; } State;

const volatile u32 cfg_swapv = 0;
const volatile u32 cfg_swapt = 0;
const volatile u32 cfg_vaddr = 0;

int radio_ui_hook(void* veh, void* a1);
int radio_ui_tap(u32 cur);
int radio_ui_tick(void);
static u64 libbase(void) { return (u64)(void*)radio_ui_hook - (u64)cfg_vaddr; }
#define RDF(a) (*(volatile float*)(libbase() + (a)))
#define RDI(a) (*(volatile i32*)(libbase() + (a)))
#define RDU(a) (*(volatile u32*)(libbase() + (a)))
#define ST ((volatile State*)(libbase() + A_ST))

typedef void (*fill_t)(u32, float, float, float, float);
typedef void (*text_t)(i32, const char*, u32, i32, float, float);
typedef float (*meas_t)(i32, const char*, u32);
typedef void (*stop_t)(void*);
typedef int (*game_t)(void);
typedef void (*hud_t)(void*, void*);
typedef u32 (*next_t)(u32);
typedef void (*click_t)(u32, u32);
#define FILL ((fill_t)(libbase() + FILL_FN))
#define TEXT ((text_t)(libbase() + TEXT_FN))
#define MEAS ((meas_t)(libbase() + MEAS_FN))

static u32 vcol(u32 a, u32 r, u32 g, u32 b) { return cfg_swapv ? ((a << 24) | (r << 16) | (g << 8) | b) : ((a << 24) | (b << 16) | (g << 8) | r); }
static u32 tcol(u32 a, u32 r, u32 g, u32 b) { return cfg_swapt ? ((a << 24) | (b << 16) | (g << 8) | r) : ((a << 24) | (r << 16) | (g << 8) | b); }
static float rnd(float v) { return (float)(i32)(v + 0.5f); }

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

static void rect(u32 c, float x, float y, float w, float h) { FILL(c, rnd(x), rnd(y), rnd(x + w), rnd(y + h)); }

static void frame(u32 c, float x, float y, float w, float h, float t) {
    if (t < 1.0f) t = 1.0f;
    rect(c, x, y, w, t); rect(c, x, y + h - t, w, t); rect(c, x, y, t, h); rect(c, x + w - t, y, t, h);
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

static i32 fit_name(char* dst, const char* src, float maxw, i32 layer) {
    i32 n = 0;
    if (!src) { dst[0] = 0; return 0; }
    while (src[n] && n < 90) { dst[n] = src[n]; n++; }
    if (n > 4 && dst[n - 4] == '.' && (dst[n - 3] | 32) == 'a' && (dst[n - 2] | 32) == 'm' && (dst[n - 1] | 32) == 'a') n -= 4;
    dst[n] = 0;
    i32 cut = 0;
    while (n > 4 && MEAS(layer, dst, 0) > maxw) { n--; dst[n] = 0; cut = 1; }
    if (cut) { dst[n - 1] = '.'; dst[n - 2] = '.'; }
    return n;
}

static float ease(float a) { return a * a * (3.0f - 2.0f * a); }

static void draw_text(const char* t, u32 col, i32 flags, float x, float cy, const Lay* l) {
    TEXT(LAYER, t, col, flags, rnd(x), rnd(cy - TXT_H * 0.5f * l->k));
}

static i32 in_box(float px, float py, float x, float y, float w, float h) { return px >= x && px <= x + w && py >= y && py <= y + h; }

static void next_station(void* veh) {
    if (!veh) return;
    volatile u8* b = (volatile u8*)((u64)veh + 0x7ffu);
    ((click_t)(libbase() + CLICK_FN))(0x20, 0xac44);
    *b = (u8)((next_t)(libbase() + NEXT_FN))(*b);
    RDU(A_NAMETIMER) = 0x168;
}

static void handle_tap(const Lay* l, float rx, float ry, i32 active, i32 cur, i32 n, volatile State* s) {
    float k = l->k;
    float px = (rx - l->left) / k, py = (ry - l->top) / k;
    if (s->anim < 0.97f) return;
    if (in_box(px, py, PW - 76, 10, 60, 58)) { s->want = 0; return; }
    if (in_box(px, py, 566, 92, 76, 64)) { if (active && n > 0) apply_pick((u32)((cur <= 0) ? n - 1 : cur - 1)); return; }
    if (in_box(px, py, 650, 92, 76, 64)) { if (active && n > 0) apply_pick((u32)((cur < 0 || cur + 1 >= n) ? 0 : cur + 1)); return; }
    if (in_box(px, py, 740, 92, 172, 64)) { next_station((void*)s->veh); return; }
    if (in_box(px, py, PW - 72, LIST_Y, 56, 106)) { if (s->top > 0) s->top--; return; }
    if (in_box(px, py, PW - 72, LIST_Y + 114, 56, 106)) { if (s->top + ROWS < n) s->top++; return; }
    if (px > LIST_X && px < LIST_X + LIST_W && py > LIST_Y && py < LIST_Y + ROWS * ROW_STEP) {
        i32 r = (i32)((py - LIST_Y) / ROW_STEP);
        i32 idx = s->top + r;
        if (r >= 0 && r < ROWS && idx < n && active) apply_pick((u32)idx);
    }
}

static void button(const Lay* l, float ox, float oy, float x, float y, float w, float h, const char* t, u32 fillc, u32 ringc, u32 textc) {
    float k = l->k;
    rect(fillc, ox + x * k, oy + y * k, w * k, h * k);
    frame(ringc, ox + x * k, oy + y * k, w * k, h * k, 2.0f * k);
    draw_text(t, textc, 1, ox + (x + w * 0.5f) * k, oy + (y + h * 0.5f) * k, l);
}

static void draw_panel(const Lay* l, float e, i32 active, i32 cur, i32 n, i32 st, volatile State* s) {
    float k = l->k;
    float slide = (1.0f - e) * (l->H - l->top + 8.0f * k);
    float ox = l->left, oy = l->top + slide;
    u32 line = vcol(170, 255, 255, 255), dark = vcol(240, 24, 25, 29), mid = vcol(255, 44, 46, 52), orange = vcol(255, 255, 140, 0), green = vcol(255, 30, 215, 96);
    u32 white = tcol(255, 255, 255, 255), grey = tcol(255, 170, 172, 178);
    rect(dark, ox, oy, PW * k, PH * k);
    frame(line, ox, oy, PW * k, PH * k, 2.0f * k);
    draw_text("RADIO", white, 0x10, ox + 40 * k, oy + 38 * k, l);
    {
        float pxl = ox + (PW - 262.0f) * k, pyl = oy + 14 * k;
        rect(vcol(255, 26, 27, 30), pxl, pyl, 150 * k, 44 * k);
        frame(active ? green : vcol(255, 120, 122, 128), pxl, pyl, 150 * k, 44 * k, 2.0f * k);
        rect(active ? green : vcol(255, 120, 122, 128), pxl + 110 * k, pyl + 12 * k, 20 * k, 20 * k);
        draw_text(active ? "ON" : "OFF", active ? tcol(255, 30, 215, 96) : grey, 0, pxl + 22 * k, pyl + 22 * k, l);
    }
    button(l, ox, oy, PW - 76, 10, 60, 58, "X", mid, line, white);
    rect(vcol(130, 120, 122, 128), ox + 24 * k, oy + 78 * k, (PW - 48.0f) * k, 2 * k);

    char buf[96];
    if (active && cur >= 0 && cur < n) fit_name(buf, song_name(cur), 500.0f * k, LAYER);
    else { buf[0] = 'R'; buf[1] = 'a'; buf[2] = 'd'; buf[3] = 'i'; buf[4] = 'o'; buf[5] = ' '; buf[6] = 'o'; buf[7] = 'f'; buf[8] = 'f'; buf[9] = 0; }
    draw_text(buf, white, 0, ox + 40 * k, oy + 112 * k, l);
    {
        char sb[16] = "STATION  ";
        if (active) { sb[8] = (char)('1' + (st - 4)); sb[9] = 0; } else { sb[7] = 0; sb[0] = 'N'; sb[1] = 'O'; sb[2] = 'N'; sb[3] = 'E'; sb[4] = 0; }
        draw_text(sb, grey, 0, ox + 40 * k, oy + 148 * k, l);
    }
    button(l, ox, oy, 566, 92, 76, 64, "<", mid, line, white);
    button(l, ox, oy, 650, 92, 76, 64, ">", mid, line, white);
    button(l, ox, oy, 740, 92, 172, 64, "STATION >", mid, orange, white);
    draw_text("PLAYLIST", grey, 0x10, ox + 40 * k, oy + 190 * k, l);

    for (i32 r = 0; r < ROWS; r++) {
        i32 idx = s->top + r;
        if (idx >= n) break;
        float ry = oy + (LIST_Y + r * ROW_STEP) * k, rx = ox + LIST_X * k;
        i32 sel = (active && idx == cur);
        rect(sel ? vcol(255, 70, 44, 6) : vcol(235, 32, 33, 38), rx, ry, LIST_W * k, ROW_H * k);
        frame(sel ? orange : vcol(120, 255, 255, 255), rx, ry, LIST_W * k, ROW_H * k, 2.0f * k);
        char nb[4];
        nb[0] = (char)('0' + (idx + 1) / 10); nb[1] = (char)('0' + (idx + 1) % 10); nb[2] = 0;
        draw_text(nb, sel ? tcol(255, 255, 140, 0) : grey, 0, rx + 14 * k, ry + ROW_H * 0.5f * k, l);
        fit_name(buf, song_name(idx), (LIST_W - 90.0f) * k, LAYER);
        draw_text(buf, white, 0, rx + 62 * k, ry + ROW_H * 0.5f * k, l);
    }
    button(l, ox, oy, PW - 72, LIST_Y, 56, 106, "^", mid, line, s->top > 0 ? white : grey);
    button(l, ox, oy, PW - 72, LIST_Y + 114, 56, 106, "v", mid, line, (s->top + ROWS < n) ? white : grey);
}

int __attribute__((section(".text.radio_ui_hook"), noinline, used)) radio_ui_hook(void* veh, void* a1) {
    ((hud_t)(libbase() + HUD_FN))(veh, a1);
    volatile State* s = ST;
    float W = RDF(A_RW), H = RDF(A_RH);
    if (!s->init) { s->init = 1; s->anim = 0.0f; s->want = 0; s->top = 0; s->lastcur = -1; s->veh = 0; }
    if (!veh || *(volatile unsigned char*)(libbase() + A_PAUSE) || !(W > 200.0f && H > 200.0f)) return 0;
    if (s->want && !s->veh) s->veh = (u64)veh;
    if (s->want && s->veh != (u64)veh) { s->want = 0; s->veh = 0; }
    s->lastdraw = s->frame;
    Lay l;
    layout(&l, W, H);
    i32 st = RDI(A_STATE);
    i32 active = ((u32)(st - 4) < 5u);
    i32 n = song_count();
    i32 cur = -1;
    if (active) { cur = (i32)RDU(A_TRACK + 4u * (u32)st); if (cur >= n) cur = -1; }
    i32 tx = RDI(A_TX);
    if (tx >= 0 && s->want && s->anim > 0.0f) {
        float rx = (float)tx, ry = (float)RDI(A_TY);
        float px = (rx - l.left) / l.k, py = (ry - l.top) / l.k;
        if (px >= 0 && py >= 0 && px <= PW && py <= PH) { handle_tap(&l, rx, ry, active, cur, n, s); RDI(A_TX) = -1; }
    }
    if (s->want) { s->anim += 0.075f; if (s->anim > 1.0f) s->anim = 1.0f; }
    else { s->anim -= 0.075f; if (s->anim < 0.0f) s->anim = 0.0f; s->veh = 0; }
    if (s->lastcur != cur) {
        s->lastcur = cur;
        if (cur >= 0) {
            if (cur < s->top) s->top = cur;
            else if (cur >= s->top + ROWS) s->top = cur - ROWS + 1;
        }
    }
    if (s->top > n - ROWS) s->top = n - ROWS;
    if (s->top < 0) s->top = 0;
    if (s->anim > 0.0f) draw_panel(&l, ease(s->anim), active, cur, n, st, s);
    return 0;
}

int __attribute__((noinline, used)) radio_ui_tap(u32 cur) {
    volatile State* s = ST;
    if (s->want) { s->want = 0; }
    else { s->want = 1; s->veh = 0; s->lastdraw = s->frame; s->lastcur = -2; }
    return (int)cur;
}

int __attribute__((noinline, used)) radio_ui_tick(void) {
    volatile State* s = ST;
    s->frame++;
    if (s->want && s->frame - s->lastdraw > 6u) { s->want = 0; s->veh = 0; }
    return ((game_t)(libbase() + GAME_FN))();
}

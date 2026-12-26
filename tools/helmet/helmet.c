/* Helmet, core step (Payback 3 v3.0.5 arm64, scripts/patch_helmet.py). Freestanding, position independent (-mcmodel=tiny).
 * Chains onto two sites that patch_radio_ui.py already redirects (the target of the existing `bl` is read at patch time and stored in cfg_next_*):
 *   hook_hud   0x215230  vehicle HUD draw (x0 = the vehicle, x1): runs the previous hook, then draws the HELMET button (text), handles its tap,
 *              gives back part of the health lost while the helmet is on, and prints a probe line (vehicle type bytes) so the bike rule can be read from a device.
 *   hook_tick  0x329ea4  frame loop: runs the previous hook, switches the helmet off when the in-vehicle flag (0x537e3d8, patch_camera_btn.py) is clear.
 * Game data (lib-relative, all read from the lib): TX/TY tap 0x5d6570/74 (-1 none), RW/RH render size 0x2ac5db8/bc, pause byte 0x2f54645, TEXT 0x22f308, MEAS 0x22eb58,
 *   CLICK 0x1caa50 (0x20, 0xac44), local ped: slot 0x2faeb70, table 0x2fb2d40 (256 byte entries, u16 id at +0xc2, or +0xc0 when +0xc2 is 0xffff), pointers 0x2faed38,
 *   ped health i16 at +0x600, ped vehicle pointer at +0x648 (read in 0x26bd6c), vehicle+0x18 = type info.
 * State (patch_menu zero page + 0x700): u32 on, i32 last health, u64 ped. Not tested in game. */
typedef unsigned int u32; typedef int i32; typedef unsigned long u64; typedef unsigned short u16; typedef unsigned char u8; typedef short i16;
const volatile u32 cfg_vaddr = 0, cfg_next_hud = 0, cfg_next_tick = 0;
#define A_RW 0x2ac5db8ul
#define A_RH 0x2ac5dbcul
#define A_TX 0x5d6570ul
#define A_TY 0x5d6574ul
#define A_PAUSE 0x2f54645ul
#define TEXT_FN 0x22f308ul
#define MEAS_FN 0x22eb58ul
#define CLICK_FN 0x1caa50ul
#define INVEH 0x537e3d8ul
#define ST 0x537e558ul
#define SLOT 0x2faeb70ul
#define PEDTAB 0x2fb2d40ul
#define PEDS 0x2faed38ul
#define HP_OFF 0x600
#define GIVE_NUM 2   /* gives back 2/5 of each loss */
#define GIVE_DEN 5
typedef struct { u32 on; i32 last; u64 ped; } State;
typedef void (*text_t)(i32, const char*, u32, i32, float, float);
typedef float (*meas_t)(i32, const char*, u32);
typedef void (*click_t)(u32, u32);
typedef int (*hud_t)(void*, void*);
typedef int (*tick_t)(void);
int hook_hud(void* veh, void* a1);
int hook_tick(void);
static u64 base(void) { u64 p; __asm__("adr %0, cfg_vaddr" : "=r"(p)); return p - cfg_vaddr; }
static u32 col(u32 a, u32 r, u32 g, u32 b) { return (a << 24) | (b << 16) | (g << 8) | r; }   /* text colour byte order measured in game (cfg_swapt default 1 in radio_ui.c) */

static u64 local_ped(u64 b) {
    i32 slot = *(volatile i32*)(b + SLOT);
    if (slot < 0 || slot > 255) return 0;
    const u8* e = (const u8*)(b + PEDTAB + (u64)slot * 256);
    u32 id = *(const volatile u16*)(e + 0xc2);
    if (id == 0xffff) id = *(const volatile u16*)(e + 0xc0);
    if (id & 0x8000) return 0;
    u64 p = *(volatile u64*)(b + PEDS + (u64)id * 8);
    if (p < 0x10000 || (p & 7) || (p >> 47)) return 0;
    return p;
}

static int itoa_(char* o, int v) {
    char t[12]; int n = 0, k = 0;
    if (v < 0) { o[k++] = '-'; v = -v; }
    if (v == 0) t[n++] = '0';
    while (v > 0) { t[n++] = (char)('0' + v % 10); v /= 10; }
    while (n > 0) o[k++] = t[--n];
    o[k] = 0; return k;
}

int __attribute__((section(".text.first"), noinline, used)) hook_hud(void* veh, void* a1) {
    u64 b = base();
    int r = ((hud_t)(b + cfg_next_hud))(veh, a1);
    float W = *(volatile float*)(b + A_RW), H = *(volatile float*)(b + A_RH);
    if (!veh || *(volatile u8*)(b + A_PAUSE) || !(W > 200.0f && H > 200.0f)) return r;
    volatile State* s = (volatile State*)(b + ST);
    text_t text = (text_t)(b + TEXT_FN); meas_t meas = (meas_t)(b + MEAS_FN);
    const char* label = s->on ? "HELMET ON" : "HELMET OFF";
    float x = W * 0.03f, y = H * 0.40f, h = H * 0.07f;
    float w = meas(0, label, 0) + 24.0f;
    i32 tx = *(volatile i32*)(b + A_TX);
    if (tx >= 0) {
        float fx = (float)tx, fy = (float)*(volatile i32*)(b + A_TY);
        if (fx >= x - 12.0f && fx <= x + w && fy >= y - 6.0f && fy <= y + h) {
            s->on = !s->on; s->ped = 0;
            ((click_t)(b + CLICK_FN))(0x20, 0xac44);
            *(volatile i32*)(b + A_TX) = -1;
            label = s->on ? "HELMET ON" : "HELMET OFF";
        }
    }
    text(0, label, s->on ? col(255, 90, 230, 90) : col(255, 230, 230, 230), 0, x, y);
    /* probe: type info bytes of the vehicle, to tell a bike from a car (read on a device, removed once the rule is known) */
    u64 ti = *(volatile u64*)((u64)veh + 0x18);
    if (ti >= 0x10000 && !(ti & 7) && !(ti >> 47)) {
        char buf[48]; int k = 0;
        buf[k++] = 'V'; buf[k++] = ' ';
        k += itoa_(buf + k, *(volatile u8*)(ti + 0x4a0)); buf[k++] = ' ';
        k += itoa_(buf + k, *(volatile u8*)(ti + 0x4b6)); buf[k++] = ' ';
        k += itoa_(buf + k, *(volatile u8*)(ti + 0x41)); buf[k] = 0;
        text(0, buf, col(255, 255, 200, 60), 0, x, y + h);
    }
    if (s->on) {
        u64 p = local_ped(b);
        if (p) {
            volatile i16* hp = (volatile i16*)(p + HP_OFF);
            i32 hv = *hp;
            if (s->ped != p) { s->ped = p; s->last = hv; }
            else {
                if (hv < s->last && hv > 0) {
                    i32 give = (s->last - hv) * GIVE_NUM / GIVE_DEN;
                    hv += give; if (hv > s->last) hv = s->last;
                    *hp = (i16)hv;
                }
                s->last = hv;
            }
        } else s->ped = 0;
    } else s->ped = 0;
    return r;
}

int __attribute__((noinline, used)) hook_tick(void) {
    u64 b = base();
    if (!*(volatile u8*)(b + INVEH)) { volatile State* s = (volatile State*)(b + ST); s->on = 0; s->ped = 0; }
    return ((tick_t)(b + cfg_next_tick))();
}

/* Helmet, core step (Payback 3 v3.0.5 arm64, scripts/patch_helmet.py). Freestanding, position independent (-mcmodel=tiny).
 * Chains onto two sites that patch_radio_ui.py already redirects (the target of the existing `bl` is read at patch time and stored in cfg_next_*):
 *   hook_hud   0x215230  vehicle HUD draw (x0 = the vehicle, x1): runs the previous hook, then draws the HELMET button (glyph 0x2a3), handles its tap,
 *              gives back part of the health lost while the helmet is on, and prints a probe line (vehicle type bytes) so the bike rule can be read from a device.
 *   hook_tick  0x329ea4  frame loop: runs the previous hook, switches the helmet off when the local ped is no longer driving.
 * Driving = the player entry has a vehicle id (+0xc2 != 0xffff) whose object is a vehicle (type byte 0), see local_ped. All ped/vehicle reads are fault-safe (pipe + EFAULT, like tools/hud/hud.c).
 * Game data (lib-relative, all read from the lib): TX/TY tap 0x5d6570/74 (-1 none), RW/RH render size 0x2ac5db8/bc, pause byte 0x2f54645, TEXT 0x22f308, MEAS 0x22eb58,
 *   CLICK 0x1caa50 (0x20, 0xac44), local ped: slot 0x2faeb70, table 0x2fb2d40 (256 byte entries, u16 id at +0xc2, or +0xc0 when +0xc2 is 0xffff), pointers 0x2faed38,
 *   ped health i16 at +0x600, vehicle+0x18 = type info.
 * State (patch_menu zero page + 0x700): u32 on, i32 last health, u64 ped. Not tested in game. */
typedef unsigned int u32; typedef int i32; typedef unsigned long u64; typedef unsigned short u16; typedef unsigned char u8; typedef short i16;
const volatile u32 cfg_vaddr = 0, cfg_next_hud = 0, cfg_next_tick = 0;
#define A_RW 0x2ac5db8ul
#define A_RH 0x2ac5dbcul
#define A_TX 0x5d6570ul
#define A_TY 0x5d6574ul
#define A_PAUSE 0x2f54645ul
#define TEXT_FN 0x22f308ul
#define GLYPH_FN 0x24f004ul
#define GW_FN 0x24f6b4ul
#define GH_FN 0x24f6d8ul
#define HELMET_GLYPH 0x2a3u   /* our own glyph (patch_glyphs.py, assets/glyphs/helmet_100.png), same size as the Camera glyph */
#define CLICK_FN 0x1caa50ul
#define ST 0x537e558ul
#define SLOT 0x2faeb70ul
#define PEDTAB 0x2fb2d40ul
#define PEDS 0x2faed38ul
#define HP_OFF 0x600
#define GIVE_NUM 2   /* gives back 2/5 of each loss */
#define GIVE_DEN 5
typedef struct { u32 on; i32 last; u64 ped; i32 rfd, wfd; } State;   /* rfd/wfd = pipe fds + 1 (0 = not created) */
typedef void (*text_t)(i32, const char*, u32, i32, float, float);
typedef void (*glyph_t)(u32, u32, float, float);   /* 0x24f004(id, abgr colour, x, y), as in tools/camera_btn/camera_btn.S */
typedef float (*gdim_t)(u32);                       /* 0x24f6b4 glyph width / 0x24f6d8 glyph height */
typedef void (*click_t)(u32, u32);
typedef int (*hud_t)(void*, void*);
typedef int (*tick_t)(void);
int hook_hud(void* veh, void* a1);
int hook_tick(void);
static u64 base(void) { u64 p; __asm__("adr %0, cfg_vaddr" : "=r"(p)); return p - cfg_vaddr; }
static u32 col(u32 a, u32 r, u32 g, u32 b) { return (a << 24) | (b << 16) | (g << 8) | r; }   /* text colour byte order measured in game (cfg_swapt default 1 in radio_ui.c) */

static long sys(long n, long a, long b, long c, long d) {
    register long x8 __asm__("x8") = n, x0 __asm__("x0") = a, x1 __asm__("x1") = b, x2 __asm__("x2") = c, x3 __asm__("x3") = d;
    __asm__ volatile("svc 0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2), "r"(x3) : "memory", "cc");
    return x0;
}
/* Fault-safe read: the kernel copies the bytes into a non-blocking pipe, a bad address gives EFAULT instead of a crash. */
static int safe_read(volatile State* s, const void* src, void* dst, long n) {
    if (!s->rfd || !s->wfd) {
        int fd[2]; if (sys(59, (long)fd, 04000, 0, 0) < 0) return 0;      /* pipe2(O_NONBLOCK) */
        s->rfd = fd[0] + 1; s->wfd = fd[1] + 1;
    }
    if (sys(64, s->wfd - 1, (long)src, n, 0) != n) return 0;               /* write(wfd, src, n) */
    return sys(63, s->rfd - 1, (long)dst, n, 0) == n;                       /* read(rfd, dst, n) */
}

/* Local player entry (table at PEDTAB, 256 bytes each): u16 +0xc0 = ped id, u16 +0xc2 = vehicle id (0xffff = none). Both index the object pointer table at PEDS.
 * The game's camera selector (0x26bd6c) takes the +0xc2 object when there is one and treats an object whose type info byte (+0x18 -> +0x41) is 0 as a vehicle.
 * Returns the ped pointer (0 = none); *veh = the vehicle the ped is in (0 = on foot). */
static u64 obj_of(u64 b, volatile State* s, u32 id) {
    if (id & 0x8000) return 0;
    u64 p = 0;
    if (!safe_read(s, (const void*)(b + PEDS + (u64)id * 8), &p, 8)) return 0;
    if (p < 0x10000 || (p & 7) || (p >> 47)) return 0;
    return p;
}
static u64 local_ped(u64 b, volatile State* s, u64* veh) {
    *veh = 0;
    i32 slot = *(volatile i32*)(b + SLOT);
    if (slot < 0 || slot > 15) return 0;
    const u8* e = (const u8*)(b + PEDTAB + (u64)slot * 256);
    u32 pid = *(const volatile u16*)(e + 0xc0), vid = *(const volatile u16*)(e + 0xc2);
    u64 p = obj_of(b, s, pid);
    if (vid != 0xffff) {
        u64 v = obj_of(b, s, vid), ti = 0; u8 kind = 1;
        if (v && safe_read(s, (const void*)(v + 0x18), &ti, 8) && ti >= 0x10000 && !(ti & 7) && !(ti >> 47)
            && safe_read(s, (const void*)(ti + 0x41), &kind, 1) && kind == 0) *veh = v;
    }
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

int __attribute__((section(".text.first"), noinline, used)) hook_hud(void* v0, void* a1) {
    u64 b = base();
    int r = ((hud_t)(b + cfg_next_hud))(v0, a1);
    float W = *(volatile float*)(b + A_RW), H = *(volatile float*)(b + A_RH);
    if (*(volatile u8*)(b + A_PAUSE) || !(W > 200.0f && H > 200.0f)) return r;
    volatile State* s = (volatile State*)(b + ST);
    u64 veh; u64 p = local_ped(b, s, &veh);
    if (!veh) { s->on = 0; s->ped = 0; return r; }      /* the button exists only while driving */
    text_t text = (text_t)(b + TEXT_FN); glyph_t glyph = (glyph_t)(b + GLYPH_FN);
    float x = W * 0.9488f, y = H * 0.343f;   /* right column, directly under the money; same x as the Camera button */
    float w = ((gdim_t)(b + GW_FN))(HELMET_GLYPH), h = ((gdim_t)(b + GH_FN))(HELMET_GLYPH);
    if (!(w > 1.0f && h > 1.0f)) { w = 100.0f; h = 100.0f; }
    i32 tx = *(volatile i32*)(b + A_TX);
    if (tx >= 0) {
        float fx = (float)tx, fy = (float)*(volatile i32*)(b + A_TY);
        if (fx >= x && fx <= x + w && fy >= y && fy <= y + h) {
            s->on = !s->on; s->ped = 0;
            ((click_t)(b + CLICK_FN))(0x20, 0xac44);
            *(volatile i32*)(b + A_TX) = -1;
        }
    }
    /* icon like the Camera button; white while off, green and drawn twice while on */
    u32 c = s->on ? col(255, 90, 230, 90) : col(255, 255, 255, 255);
    glyph(HELMET_GLYPH, c, x, y);
    if (s->on) glyph(HELMET_GLYPH, c, x, y);
    /* probe: type info bytes of the vehicle, to tell a bike from a car (read on a device, removed once the rule is known) */
    u64 ti = 0; u8 q0 = 0, q1 = 0, q2 = 0;
    if (safe_read(s, (const void*)(veh + 0x18), &ti, 8) && ti >= 0x10000 && !(ti & 7) && !(ti >> 47)
        && safe_read(s, (const void*)(ti + 0x4a0), &q0, 1) && safe_read(s, (const void*)(ti + 0x4b6), &q1, 1) && safe_read(s, (const void*)(ti + 0x41), &q2, 1)) {
        char buf[48]; int k = 0;
        buf[k++] = 'V'; buf[k++] = ' ';
        k += itoa_(buf + k, q0); buf[k++] = ' ';
        k += itoa_(buf + k, q1); buf[k++] = ' ';
        k += itoa_(buf + k, q2); buf[k] = 0;
        text(0, buf, col(255, 255, 200, 60), 0, x, y + h + 4.0f);
    }
    if (s->on && p) {
        volatile i16* hp = (volatile i16*)(p + HP_OFF);
        i16 hs = 0;
        if (safe_read(s, (const void*)hp, &hs, 2)) {
            i32 hv = hs;
            if (s->ped != p) { s->ped = p; s->last = hv; }
            else {
                if (hv < s->last && hv > 0) {
                    i32 give = (s->last - hv) * GIVE_NUM / GIVE_DEN;
                    hv += give; if (hv > s->last) hv = s->last;
                    *hp = (i16)hv;
                }
                s->last = hv;
            }
        }
    } else s->ped = 0;
    return r;
}

int __attribute__((noinline, used)) hook_tick(void) {
    u64 b = base(); volatile State* s = (volatile State*)(b + ST);
    if (s->on) { u64 veh; local_ped(b, s, &veh); if (!veh) { s->on = 0; s->ped = 0; } }
    return ((tick_t)(b + cfg_next_tick))();
}

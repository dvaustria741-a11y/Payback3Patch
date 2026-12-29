/* Helmet, core step (Payback 3 v3.0.5 arm64, scripts/patch_helmet.py). Freestanding, position independent (-mcmodel=tiny).
 * Chains onto two sites that patch_radio_ui.py already redirects (the target of the existing `bl` is read at patch time and stored in cfg_next_*):
 *   hook_hud   0x215230  vehicle HUD draw (x0 = the vehicle, x1): runs the previous hook, then draws the HELMET button (glyph 0x2a3), handles its tap,
 *              gives back part of the health lost while the helmet is on, and prints a probe line (vehicle type bytes) so the bike rule can be read from a device.
 *   hook_tick  0x329ea4  frame loop: runs the previous hook, switches the helmet off when the local ped is no longer driving.
 * Driving = the player entry has a vehicle id (+0xc2 != 0xffff) whose object is a vehicle (type byte 0), see local_ped. All ped/vehicle reads are fault-safe (pipe + EFAULT, like tools/hud/hud.c).
 *   hook_anim  0x127314  the anim builder's moving-jump layer call `bl 0x364adc(ped, float* phase, float* weight)`: while the put-on / take-off animation of the local rider runs it returns true
 *              with weight 1 (clears the other layers) and phase = frame/8 of slot 35 (assets/helmet_anim.bin, tools/anim/make_puton.py: frames 9.. = one block of AN_NF frames per seat clip);
 *              otherwise it calls the real builder. Phase = frame/8 holds for any frame count (the game divides by the clip duration (n-1)/8).
 * Game data (lib-relative, all read from the lib): TX/TY tap 0x5d6570/74 (-1 none), RW/RH render size 0x2ac5db8/bc, pause byte 0x2f54645, TEXT 0x22f308, MEAS 0x22eb58,
 *   CLICK 0x1caa50 (0x20, 0xac44), local ped: slot 0x2faeb70, table 0x2fb2d40 (256 byte entries, u16 id at +0xc2, or +0xc0 when +0xc2 is 0xffff), pointers 0x2faed38,
 *   ped health i16 at +0x600, vehicle+0x18 = type info.
 * State (patch_menu zero page + 0x700): u32 on, i32 last health, u64 ped. Not tested in game. */
typedef unsigned int u32; typedef int i32; typedef unsigned long u64; typedef unsigned short u16; typedef unsigned char u8; typedef short i16; typedef long i64;
const volatile u32 cfg_vaddr = 0, cfg_next_hud = 0, cfg_next_tick = 0, cfg_next_anim = 0;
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
#define INVEH 0x537e3d8ul   /* in-vehicle flag byte written by patch_camera_btn.py's camera-setting selector hooks */
#ifndef HELMET_DIAG
#define HELMET_DIAG 0   /* 1 = yellow diagnostic lines at the left (ids, type info dump) */
#endif
#define SLOT 0x2faeb70ul
#define PEDTAB 0x2fb2d40ul
#define PEDS 0x2faed38ul
#define HP_OFF 0x600
#define AN_NF 24          /* frames per put-on block, must match tools/anim/make_puton.py NF */
#define AN_FIRST 9        /* first frame of the first block (the 9 moving-jump frames come first) */
#define AN_MS 900         /* length of the animation, ms */
#define GIVE_NUM 1   /* gives back 1/4 of each loss (was 2/5, too strong) */
#define GIVE_DEN 4
typedef struct { u32 on; i32 last; u64 ped; i32 rfd, wfd; u32 pedid; i32 an_dir, an_blk; u64 an_ped, an_t0; u32 scan_id; u64 veh, rider; u32 dbg_pos, dbg_c1, dbg_c648, dbg_fid, dbg_rc1, dbg_rc648, dbg_rfid; u64 dbg_fq, dbg_rfq; u32 dbg_calls, dbg_hits; u64 dbg_ped[3]; } State;   /* pedid = (ped object id seen on foot) + 1, 0 = unknown */   /* rfd/wfd = pipe fds + 1 (0 = not created) */
typedef void (*text_t)(i32, const char*, u32, i32, float, float);
typedef void (*glyph_t)(u32, u32, float, float);   /* 0x24f004(id, abgr colour, x, y), as in tools/camera_btn/camera_btn.S */
typedef float (*gdim_t)(u32);                       /* 0x24f6b4 glyph width / 0x24f6d8 glyph height */
typedef void (*click_t)(u32, u32);
typedef int (*hud_t)(void*, void*);
typedef int (*tick_t)(void);
typedef u32 (*anim_t)(void*, float*, float*);
int hook_hud(void* veh, void* a1);
int hook_tick(void);
u32 hook_anim(void* ped, float* ph, float* wt);
static u64 base(void) { u64 p; __asm__("adr %0, cfg_vaddr" : "=r"(p)); return p - cfg_vaddr; }
static u32 col(u32 a, u32 r, u32 g, u32 b) { return (a << 24) | (b << 16) | (g << 8) | r; }   /* text colour byte order measured in game (cfg_swapt default 1 in radio_ui.c) */

static long sys(long n, long a, long b, long c, long d) {
    register long x8 __asm__("x8") = n, x0 __asm__("x0") = a, x1 __asm__("x1") = b, x2 __asm__("x2") = c, x3 __asm__("x3") = d;
    __asm__ volatile("svc 0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2), "r"(x3) : "memory", "cc");
    return x0;
}
static u64 now_ms(void) { long ts[2] = {0, 0}; sys(113, 1, (long)ts, 0, 0); return (u64)ts[0] * 1000 + (u64)ts[1] / 1000000; }   /* clock_gettime(CLOCK_MONOTONIC) */
/* Fault-safe read: the kernel copies the bytes into a non-blocking pipe, a bad address gives EFAULT instead of a crash. */
static int safe_read(volatile State* s, const void* src, void* dst, long n) {
    if (!s->rfd || !s->wfd) {
        int fd[2]; if (sys(59, (long)fd, 04000, 0, 0) < 0) return 0;      /* pipe2(O_NONBLOCK) */
        s->rfd = fd[0] + 1; s->wfd = fd[1] + 1;
    }
    if (sys(64, s->wfd - 1, (long)src, n, 0) != n) return 0;               /* write(wfd, src, n) */
    return sys(63, s->rfd - 1, (long)dst, n, 0) == n;                       /* read(rfd, dst, n) */
}

/* Player entry (table at PEDTAB, 256 bytes each): u16 +0xc0 and +0xc2 are object ids (0xffff = none) indexing the object pointer table PEDS; which one is the ped and which
 * the vehicle was not certain (0.5 build: wrong guess), so the diagnostic lines print both. Objects carry a type info pointer at +0x18 whose byte +0x41 is 0 for vehicles
 * and 1 for peds (see the camera selector 0x26bd6c). */
static u64 obj_of(u64 b, volatile State* s, u32 id) {
    if (id & 0x8000) return 0;
    u64 p = 0;
    if (!safe_read(s, (const void*)(b + PEDS + (u64)id * 8), &p, 8)) return 0;
    if (p < 0x10000 || (p & 7) || (p >> 47)) return 0;
    return p;
}
/* type byte (+0x18 -> +0x41) of an object, 255 when it cannot be read */
static int kind_of(volatile State* s, u64 o) {
    u64 ti = 0; u8 k = 0;
    if (!o || !safe_read(s, (const void*)(o + 0x18), &ti, 8) || ti < 0x10000 || (ti & 7) || (ti >> 47)) return 255;
    return safe_read(s, (const void*)(ti + 0x41), &k, 1) ? k : 255;
}

/* the player's own ped: the object id learned while on foot (c0 then is the ped's slot; it is the vehicle's slot while mounting / driving, so only an object whose type byte is 1 = ped is accepted),
 * else object 0 (the player ped's slot in every screenshot taken on foot) when that is a ped; 0 = unknown */
static u64 player_ped(u64 b, volatile State* s) {
    u64 p = s->pedid ? obj_of(b, s, s->pedid - 1) : 0;
    if (p && kind_of(s, p) == 1) return p;
    p = obj_of(b, s, 0);
    return (p && kind_of(s, p) == 1) ? p : 0;
}

/* The rider (the seat byte ped+0xa6c is 0 for the driver, see 0x3513bc) when the game was loaded already on the bike, so no ped id was learned on foot: a ped object (type byte 1) whose vehicle pointer
 * (ped+0x648) is the bike's object. The object table PEDS has about 2048 entries; 48 are checked per frame, the id is remembered in pedid. hook_anim also looks at every ped it is called with. */
static int is_rider(volatile State* s, u64 o, u64 veh) {
    u64 q = 0; u8 seat = 1;
    return o && o != veh && kind_of(s, o) == 1 && safe_read(s, (const void*)(o + 0x648), &q, 8) && q == veh && safe_read(s, (const void*)(o + 0xa6c), &seat, 1) && seat == 0;
}
static u64 find_rider(u64 b, volatile State* s, u64 veh) {
    for (int n = 0; n < 48; n++) {
        u32 id = (s->scan_id + (u32)n) & 2047; u64 o = obj_of(b, s, id);
        if (is_rider(s, o, veh)) { s->pedid = id + 1; s->scan_id = id; return o; }
    }
    s->scan_id = (s->scan_id + 48) & 2047; return 0;
}

static int itoa_(char* o, int v) {
    char t[12]; int n = 0, k = 0;
    if (v < 0) { o[k++] = '-'; v = -v; }
    if (v == 0) t[n++] = '0';
    while (v > 0) { t[n++] = (char)('0' + v % 10); v /= 10; }
    while (n > 0) o[k++] = t[--n];
    o[k] = 0; return k;
}

static int puthex(char* o, u64 v) { int k = 0; for (int sh = 44; sh >= 0; sh -= 4) o[k++] = "0123456789abcdef"[(v >> sh) & 15]; return k; }
static int put(char* o, char tag, int v) { int k = 0; o[k++] = tag; k += itoa_(o + k, v); o[k++] = ' '; return k; }

int __attribute__((section(".text.first"), noinline, used)) hook_hud(void* v0, void* a1) {
    u64 b = base();
    int r = ((hud_t)(b + cfg_next_hud))(v0, a1);
    float W = *(volatile float*)(b + A_RW), H = *(volatile float*)(b + A_RH);
    if (*(volatile u8*)(b + A_PAUSE) || !(W > 200.0f && H > 200.0f)) return r;
    volatile State* s = (volatile State*)(b + ST);
    text_t text = (text_t)(b + TEXT_FN); glyph_t glyph = (glyph_t)(b + GLYPH_FN);
    int flag = *(volatile u8*)(b + INVEH);          /* the game's in-vehicle flag (patch_camera_btn.py): the Camera button shows only while it is 0 */
    i32 slot = *(volatile i32*)(b + SLOT);
    u32 c0 = 0xffff, c2 = 0xffff; u64 o0 = 0, o2 = 0;  /* c0 = ped id on foot, the vehicle's pool slot while driving; c2 was 65535 in every screenshot */
    if (slot >= 0 && slot <= 15) {
        const u8* e = (const u8*)(b + PEDTAB + (u64)slot * 256);
        c0 = *(const volatile u16*)(e + 0xc0); c2 = *(const volatile u16*)(e + 0xc2);
        o0 = obj_of(b, s, c0); o2 = obj_of(b, s, c2);
    }
#if HELMET_DIAG
    /* ---- diagnostic lines (yellow, left, under the health bar): read them in a screenshot on foot / in a car / on a bike ---- */
    {
        char buf[64]; int k; float dy = H * 0.033f, yy = H * 0.47f, dx = W * 0.03f; u32 yc = col(255, 255, 200, 60);
        k = 0; k += put(buf + k, 'F', flag); k += put(buf + k, 'S', slot); k += put(buf + k, 'A', (int)c0); k += put(buf + k, 'B', (int)c2); buf[k] = 0;
        text(0, buf, yc, 0, dx, yy);
        /* model data of the object the player entry points at (vehicle while driving): type info pointer and its bytes, no alignment test */
        u64 ti = 0; u8 q41 = 0, q4a = 0, q4b = 0, q5d = 0; u32 w5d = 0;
        int okti = o0 && safe_read(s, (const void*)(o0 + 0x18), &ti, 8);
        int okb = okti && safe_read(s, (const void*)(ti + 0x41), &q41, 1);
        if (okb) { safe_read(s, (const void*)(ti + 0x4a0), &q4a, 1); safe_read(s, (const void*)(ti + 0x4b6), &q4b, 1); safe_read(s, (const void*)(ti + 0x5dc), &w5d, 4); }
        q5d = (u8)w5d;
        k = 0; buf[k++] = 'T'; buf[k++] = ':'; k += puthex(buf + k, ti); buf[k++] = ' '; k += put(buf + k, 'r', okti * 2 + okb); buf[k] = 0;
        text(0, buf, yc, 0, dx, yy + dy);
        k = 0; k += put(buf + k, 'a', q41); k += put(buf + k, 'b', q4a); k += put(buf + k, 'c', q4b); k += put(buf + k, 'd', q5d); buf[k] = 0;
        text(0, buf, yc, 0, dx, yy + dy * 2.0f);
        k = 0; buf[k++] = 'O'; buf[k++] = ':'; k += puthex(buf + k, o0); buf[k] = 0;
        text(0, buf, yc, 0, dx, yy + dy * 3.0f);
        /* seat clip as the anim builder computes it (0x125594 / 0x1255a0): seat = 0x3513bc(ped) (0xbc driver), clip = 0x35181c(type info, seat) */
        {
            int seat = -2, idx = -2; u64 pedo = s->pedid ? obj_of(b, s, s->pedid - 1) : 0;
            if (flag && pedo && okti) { seat = ((int (*)(u64))(b + 0x3513bcul))(pedo); idx = ((int (*)(u64, int))(b + 0x35181cul))(ti, seat); }
            k = 0; buf[k++] = 'C'; buf[k++] = ':'; k += put(buf + k, 's', seat); k += put(buf + k, 'i', idx); buf[k] = 0;
            text(0, buf, yc, 0, dx, yy + dy * 4.0f);
        }
        /* player entry raw (u16 at +0xb8 .. +0xd6), the first object (id 0) and a rolling census of the 2048-entry object table: peds (type byte 1) and how many of them point at a vehicle (+0x648) */
        {
            const u8* e = (const u8*)(b + PEDTAB + (u64)((slot >= 0 && slot <= 15) ? slot : 0) * 256);
            k = 0; buf[k++] = 'E'; buf[k++] = ':'; for (int j = 0; j < 8; j++) { k += itoa_(buf + k, (int)*(const volatile u16*)(e + 0xb8 + 2 * j)); buf[k++] = ' '; } buf[k] = 0;
            text(0, buf, yc, 0, dx, yy + dy * 10.0f);
            k = 0; buf[k++] = 'F'; buf[k++] = ':'; for (int j = 8; j < 16; j++) { k += itoa_(buf + k, (int)*(const volatile u16*)(e + 0xb8 + 2 * j)); buf[k++] = ' '; } buf[k] = 0;
            text(0, buf, yc, 0, dx, yy + dy * 11.0f);
            for (int n = 0; n < 64; n++) {
                u32 id = (s->dbg_pos + (u32)n) & 2047; u64 o = obj_of(b, s, id), q = 0;
                if (o && kind_of(s, o) == 1) { s->dbg_c1++; if (safe_read(s, (const void*)(o + 0x648), &q, 8) && q) { s->dbg_c648++; if (!s->dbg_fid) { s->dbg_fid = id + 1; s->dbg_fq = q; } } }
            }
            s->dbg_pos += 64;
            if (s->dbg_pos >= 2048) { s->dbg_pos = 0; s->dbg_rc1 = s->dbg_c1; s->dbg_rc648 = s->dbg_c648; s->dbg_rfid = s->dbg_fid; s->dbg_rfq = s->dbg_fq; s->dbg_c1 = s->dbg_c648 = s->dbg_fid = 0; s->dbg_fq = 0; }
            k = 0; buf[k++] = 'Y'; buf[k++] = ':'; k += put(buf + k, 'p', (int)s->dbg_rc1); k += put(buf + k, 'v', (int)s->dbg_rc648); k += put(buf + k, 'f', (int)s->dbg_rfid) ; buf[k] = 0;
            text(0, buf, yc, 0, dx, yy + dy * 12.0f);
            k = 0; buf[k++] = 'Q'; buf[k++] = ':'; k += puthex(buf + k, s->dbg_rfq); buf[k] = 0;
            text(0, buf, yc, 0, dx, yy + dy * 13.0f);
        }
        /* put-on animation state: local ped object (from the ped id learned on foot), seat clip byte, the hook's counters and the last distinct ped pointers it was called with */
        {
            u64 pd = player_ped(b, s); if (!pd) pd = s->rider; u8 s4a = 0;
            if (okb) safe_read(s, (const void*)(ti + 0x4a2), &s4a, 1);
            k = 0; buf[k++] = 'P'; buf[k++] = ':'; k += puthex(buf + k, pd); buf[k++] = ' '; k += put(buf + k, 'c', s4a); k += put(buf + k, 'i', (int)s->pedid); buf[k] = 0;
            text(0, buf, yc, 0, dx, yy + dy * 5.0f);
            k = 0; k += put(buf + k, 'n', (int)s->dbg_calls); k += put(buf + k, 'h', (int)s->dbg_hits); k += put(buf + k, 'a', s->an_ped != 0); buf[k] = 0;
            text(0, buf, yc, 0, dx, yy + dy * 6.0f);
        }
    }
#endif
    if (!flag) { s->veh = 0; s->rider = 0; s->on = 0; s->ped = 0; s->an_ped = 0; if (c0 != 0xffff && o0 && kind_of(s, o0) == 1) s->pedid = c0 + 1; return r; }
    /* bike test, measured in game: the vehicle's type info (object +0x18) has byte +0x41 == 0 (a vehicle; peds have 1) and byte +0x4a0 == 7 on both bikes (police, sport), 0 on a car */
    int seatclip = 0;     /* the driver's seat clip of this vehicle = byte +0x4a2 of its type info (see 0x35181c; 27 = police bike, 15 / 9 = cars) */
    {
        u64 ti = 0; u8 kind = 1, cls = 0, sc = 0;
        int bike = o0 && safe_read(s, (const void*)(o0 + 0x18), &ti, 8) && ti >= 0x10000
                   && safe_read(s, (const void*)(ti + 0x41), &kind, 1) && kind == 0
                   && safe_read(s, (const void*)(ti + 0x4a0), &cls, 1) && cls == 7;
        if (!bike) { s->veh = 0; s->rider = 0; s->on = 0; s->ped = 0; s->an_ped = 0; return r; }
        if (s->veh != o0) { s->veh = o0; s->rider = 0; }                      /* a different bike: look for its rider again */      /* the button exists only on a bike */
        if (safe_read(s, (const void*)(ti + 0x4a2), &sc, 1)) seatclip = sc;
    }
    float x = W * 0.9425f, y = H * 0.343f;   /* right column, directly under the money; same x as the Camera button */
    float w = ((gdim_t)(b + GW_FN))(HELMET_GLYPH), h = ((gdim_t)(b + GH_FN))(HELMET_GLYPH);
    if (!(w > 1.0f && h > 1.0f)) { w = 100.0f; h = 100.0f; }
    /* the player's own ped (its object id was seen on foot; c0 is the vehicle's slot while driving); unknown when the game was loaded inside a vehicle */
    u64 p = player_ped(b, s);
    if (!p && s->rider) { if (is_rider(s, s->rider, o0)) p = s->rider; else s->rider = 0; }
    if (!p) p = find_rider(b, s, o0);
    i32 tx = *(volatile i32*)(b + A_TX);
    if (tx >= 0) {
        float fx = (float)tx, fy = (float)*(volatile i32*)(b + A_TY);
        if (fx >= x && fx <= x + w && fy >= y && fy <= y + h) {
            s->on = !s->on; s->ped = 0;
            if (p && (seatclip == 27 || seatclip == 28)) {     /* hands to the head and back (backwards when taking it off); other bikes: no animation */
                s->an_blk = seatclip == 27 ? 0 : 1; s->an_dir = s->on ? 1 : -1; s->an_ped = p; s->an_t0 = now_ms();
            }
            ((click_t)(b + CLICK_FN))(0x20, 0xac44);
            *(volatile i32*)(b + A_TX) = -1;
        }
    }
    /* icon like the Camera button; white while off, green and drawn twice while on */
    u32 c = s->on ? col(255, 90, 230, 90) : col(255, 255, 255, 255);
    glyph(HELMET_GLYPH, c, x, y);
    if (s->on) glyph(HELMET_GLYPH, c, x, y);
    /* damage give-back on the player's own ped */
    if (s->on && p) {
        volatile i16* hp = (volatile i16*)(p + HP_OFF);
        i16 hs = 0;
        if (safe_read(s, (const void*)hp, &hs, 2)) {
            i32 hv = hs;
            if (hv < 1 || hv > 255) { s->ped = 0; return r; }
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

u32 __attribute__((noinline, used)) hook_anim(void* ped, float* ph, float* wt) {
    u64 b = base(); volatile State* s = (volatile State*)(b + ST);
#if HELMET_DIAG
    s->dbg_calls++; if (s->an_ped && (u64)ped == s->an_ped) s->dbg_hits++;
    if ((u64)ped != s->dbg_ped[0] && (u64)ped != s->dbg_ped[1] && (u64)ped != s->dbg_ped[2]) { s->dbg_ped[2] = s->dbg_ped[1]; s->dbg_ped[1] = s->dbg_ped[0]; s->dbg_ped[0] = (u64)ped; }
#endif
    if (s->veh && !s->rider && is_rider(s, (u64)ped, s->veh)) s->rider = (u64)ped;       /* the anim builder sees every ped: the one whose vehicle is the bike and whose seat is 0 */
    if (s->an_ped && (u64)ped == s->an_ped) {
        i64 dt = (i64)(now_ms() - s->an_t0);
        if (dt >= 0 && dt < AN_MS) {
            float u = (float)dt / (float)AN_MS;
            if (s->an_dir < 0) u = 1.0f - u;
            *wt = 1.0f;                                                     /* > 0.9999: replaces every other layer (the seat pose is inside the block) */
            *ph = ((float)(AN_FIRST + s->an_blk * AN_NF) + u * (float)(AN_NF - 1)) * 0.125f;
            return 1;
        }
        s->an_ped = 0;
    }
    return ((anim_t)(b + cfg_next_anim))(ped, ph, wt);
}

int __attribute__((noinline, used)) hook_tick(void) {
    u64 b = base(); volatile State* s = (volatile State*)(b + ST);
    if (s->on && !*(volatile u8*)(b + INVEH)) { s->on = 0; s->ped = 0; }
    return ((tick_t)(b + cfg_next_tick))();
}

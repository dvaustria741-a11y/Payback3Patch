/* Parkour / climbing (v1). Freestanding C, built by build.py -> assets/climb_code.bin, installed by scripts/patch_climb.py. See docs/CLIMB.md.
 *  hook_tick  (asm, at 0x2d8260, replaces `bl 0x364ac8`): does what 0x364ac8 does (stores the desired-move vector), then saves every register and runs climb_tick_c(ped).
 *  hook_anim  (at 0x127314, replaces `bl 0x364adc`, the moving-jump layer builder): while the local ped climbs it returns clip 35 with weight 1 and
 *             phase = frame/8 (frame f of the slot-35 clip, see tools/anim/make_climb.py); otherwise it calls the real builder.
 * Trigger: the game's own jump just started (velocity y == the jump constant) while a low wall / ledge is straight ahead.
 * Motion: every tick the ped velocity is set so the ped follows a smooth key-framed path (path speed + a soft correction towards the real position, collisions stay on).
 *  hook_jump  (at 0x2d6c40, replaces `bl 0x365044`, the player jump call): records the Jump button press (its byte is cleared by the game right after the call), then runs the real code.
 * Ledge climb: reach -> HANG (mode 2, loops the hang clip, ped held still) until Jump is pressed again -> pull up -> stand. The held weapon is holstered during the climb (displayed weapon id +0xadc = 0x14) and restored after. */
typedef unsigned char u8; typedef unsigned short u16; typedef unsigned int u32; typedef unsigned long u64; typedef int i32; typedef short i16; typedef signed char i8;
const volatile u32 cfg_vaddr = 0;
#define ST 0x537ed00ul
#define SLOT 0x2faeb70ul
#define PEDTAB 0x2fb2d40ul
#define PEDS 0x2faed38ul
#define RAY_STATIC 0x50eec8ul   /* float (vec3* origin, vec3* dir, void** hit, s0=tmin, s1=tmax) -> hit t (>= tmax = miss) */
#define ANIM_ORIG 0x364adcul
#define JUMP_ORIG 0x365044ul
#define CLIP 35
#define JUMP_VY 0x3dc80577u
#define F_REACH 9
#define F_HANG 31
#define F_PULL 57
#define F_STAND_END 118
#define F_VAULT 119
#define F_VAULT_END 140
typedef struct { u32 mode, ticks, cool, vault; u64 ped; u32 guard, pg; i32 hp, pad; i32 rfd, wfd; float f, off;
                 float kf[7], kx[7], kz[7], ky[7]; u32 nk; u32 jmp, wpn, hang, air, quick; } State;
typedef float (*ray_t)(float*, float*, void**, float, float);
typedef u32 (*anim_t)(void*, float*, float*);
u32 hook_anim(void* ped, float* ph, float* wt);
u32 hook_jump(u64 ped, u32 j, u32 dt);
typedef u32 (*jump_t)(u64, u32, u32);
void climb_tick_c(u64 ped);
static u64 base(void) { u64 p; __asm__("adr %0, cfg_vaddr" : "=r"(p)); return p - cfg_vaddr; }
static long sys(long n, long a, long b, long c, long d) {
    register long x8 __asm__("x8") = n, x0 __asm__("x0") = a, x1 __asm__("x1") = b, x2 __asm__("x2") = c, x3 __asm__("x3") = d;
    __asm__ volatile("svc 0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2), "r"(x3) : "memory", "cc");
    return x0;
}
static int safe_read(volatile State* s, const void* src, void* dst, long n) {   /* fault-safe read through a pipe (EFAULT instead of a crash) */
    if (!s->rfd || !s->wfd) { int fd[2]; if (sys(59, (long)fd, 04000, 0, 0) < 0) return 0; s->rfd = fd[0] + 1; s->wfd = fd[1] + 1; }
    if (sys(64, s->wfd - 1, (long)src, n, 0) != n) return 0;
    return sys(63, s->rfd - 1, (long)dst, n, 0) == n;
}
static u64 local_ped(u64 b, volatile State* s) {
    i32 slot = *(volatile i32*)(b + SLOT);
    if (slot < 0 || slot > 15) return 0;
    const u8* e = (const u8*)(b + PEDTAB + (u64)slot * 256);
    u32 id = *(const volatile u16*)(e + 0xc2);
    if (id == 0xffff) id = *(const volatile u16*)(e + 0xc0);
    if (id & 0x8000) return 0;
    u64 p = 0;
    if (!safe_read(s, (const void*)(b + PEDS + (u64)id * 8), &p, 8)) return 0;
    if (p < 0x10000 || (p & 7) || (p >> 47)) return 0;
    return p;
}
static float sqrt_(float x) { float r; __asm__("fsqrt %s0, %s1" : "=w"(r) : "w"(x)); return r; }
static float fabs_(float x) { return x < 0 ? -x : x; }
/* world ray: returns t (tmax when nothing), normal in n[3] */
static float ray(u64 b, volatile State* s, float ox, float oy, float oz, float dx, float dy, float dz, float tmax, float* n) {
    float o[3] = {ox, oy, oz}, d[3] = {dx, dy, dz}; void* tri = 0;
    float t = ((ray_t)(b + RAY_STATIC))(o, d, &tri, 0.0f, tmax);
    n[0] = 0; n[1] = 1; n[2] = 0;
    if (!(t < tmax) || !(t >= 0.0f)) return tmax;
    if (tri) { float h[3]; if (safe_read(s, (const u8*)tri + 4, h, 12)) { n[0] = h[0]; n[1] = h[1]; n[2] = h[2]; } }
    return t;
}
static void key(volatile State* s, float f, float x, float y, float z) { u32 i = s->nk++; s->kf[i] = f; s->kx[i] = x; s->ky[i] = y; s->kz[i] = z; }
static float tan_(volatile float* a, volatile State* s, u32 i) {   /* key tangent: zero at the ends and next to a hold (equal neighbours), else the chord slope */
    if (i == 0 || i + 1 >= s->nk) return 0.0f;
    if (a[i] == a[i - 1] || a[i] == a[i + 1]) return 0.0f;
    return (a[i + 1] - a[i - 1]) / (s->kf[i + 1] - s->kf[i - 1]);
}
static float herm(volatile float* a, volatile State* s, u32 i, float u, float h) {
    float u2 = u * u, u3 = u2 * u;
    return (2 * u3 - 3 * u2 + 1) * a[i - 1] + (u3 - 2 * u2 + u) * h * tan_(a, s, i - 1) + (-2 * u3 + 3 * u2) * a[i] + (u3 - u2) * h * tan_(a, s, i);
}
static void target(volatile State* s, float f, float* x, float* y, float* z) {
    u32 i = 1;
    while (i < s->nk - 1 && f > s->kf[i]) i++;
    float f0 = s->kf[i - 1], f1 = s->kf[i], h = f1 - f0, u = (f - f0) / h;
    if (u < 0) u = 0; if (u > 1) u = 1;
    *x = herm(s->kx, s, i, u, h); *y = herm(s->ky, s, i, u, h); *z = herm(s->kz, s, i, u, h);   /* cubic Hermite: speed is continuous, no stop at every key */
}
static void holster(volatile State* s, u64 ped, int on) {   /* the game's own holster: displayed weapon id (+0xadc) = 0x14 (none); restoring copies the selected weapon (+0x604) back */
    volatile i32* w = (volatile i32*)(ped + 0xadc);
    if (on) { s->wpn = 1; if (*w != 0x14) { *w = 0x14; *(volatile u64*)(ped + 0xb08) = 0; *(volatile u8*)(ped + 0xb10) = 0; } }
    else if (s->wpn) { s->wpn = 0; *w = *(volatile i32*)(ped + 0x604); *(volatile u64*)(ped + 0xb08) = 0; *(volatile u8*)(ped + 0xb10) = 0; }
}
static void finish(volatile State* s, u64 ped) {
    volatile float* V = (volatile float*)(ped + 0x210);
    V[0] = 0; V[1] = 0; V[2] = 0; holster(s, ped, 0);
    s->mode = 0; s->cool = 45; s->hang = 0; if (s->guard > 90) s->guard = 90;
}

static void try_dir(u64 b, volatile State* s, u64 ped, float dx, float dz) {
    volatile float* P = (volatile float*)(ped + 0x1cc);
    float px = P[0], py = P[1], pz = P[2];
    float n[3];
    float tg = ray(b, s, px, py + 0.5f, pz, 0, -1, 0, 4.5f, n); if (tg >= 4.5f) return;
    float gy = py + 0.5f - tg;                                    /* ground under the feet */
    float tw = ray(b, s, px, gy + 0.5f, pz, dx, 0, dz, 1.5f, n);   /* wall ahead of the chest (low, then high) */
    if (tw >= 1.5f) tw = ray(b, s, px, gy + 1.3f, pz, dx, 0, dz, 1.5f, n);
    if (tw >= 1.5f || (s->quick && tw > 0.95f)) return;
    if (fabs_(n[1]) > 0.5f || n[0] * dx + n[2] * dz > -0.2f) return;                         /* must be a vertical face turned towards us */
    float wx = px + dx * tw, wz = pz + dz * tw;
    float tt = ray(b, s, wx + dx * 0.25f, gy + 3.4f, wz + dz * 0.25f, 0, -1, 0, 3.6f, n); if (tt >= 3.6f) return;
    if (n[1] < 0.7f) return;                                     /* flat top */
    float top = gy + 3.4f - tt, H = top - gy;
    if (H < 0.55f || H > 2.9f || top - py > 2.15f) return;
    if (s->quick && (H < 0.95f || H > 2.0f)) return;               /* running into a wall: only clearly climbable heights */   /* hands must reach the top from where the jump has taken us */
    s->nk = 0; s->off = py - gy; s->vault = 0;
    if (H < 1.2f) {                                              /* vault: find the ground behind the obstacle */
        float L = 0, ly = gy; u32 ok = 0;
        for (int k = 1; k <= 7; k++) {
            float dd = 0.3f + 0.25f * k;
            float t2 = ray(b, s, wx + dx * dd, top + 0.3f, wz + dz * dd, 0, -1, 0, 3.0f, n);
            if (t2 < 3.0f && top + 0.3f - t2 < top - 0.3f) { L = dd + 0.3f; ly = top + 0.3f - t2; ok = 1; break; }
        }
        if (!ok) return;
        if (ray(b, s, wx, top + 1.0f, wz, dx, 0, dz, L + 0.3f, n) < L + 0.3f) return;     /* head height clear */
        key(s, F_VAULT, px, gy, pz); key(s, 127, wx - dx * (tw < 0.45f ? tw : 0.45f), top + 0.25f, wz - dz * (tw < 0.45f ? tw : 0.45f));
        key(s, 133, wx + dx * 0.20f, top + 0.25f, wz + dz * 0.20f); key(s, F_VAULT_END, wx + dx * L, ly, wz + dz * L);
        s->f = F_VAULT; s->vault = 1;
    } else {
        if (ray(b, s, wx + dx * 0.45f, top + 0.1f, wz + dz * 0.45f, 0, 1, 0, 1.7f, n) < 1.7f) return;   /* room to stand up */
        if (ray(b, s, wx + dx * 0.6f, top + 0.5f, wz + dz * 0.6f, 0, -1, 0, 1.0f, n) >= 1.0f) return;     /* the top must continue to the stand point (no thin railings) */
        float hy = top - 1.95f; if (hy < gy) hy = gy;
        float so = tw < 0.55f ? tw : 0.55f;                          /* stand-off from the wall: where we already are, never pushing into it */
        float hx = wx - dx * so, hz = wz - dz * so, ty = top + 0.03f;
        key(s, F_REACH, px, gy, pz); key(s, 28, hx, hy, hz); key(s, 56, hx, hy, hz); key(s, 84, hx, ty, hz);
        key(s, 94, wx + dx * 0.30f, ty, wz + dz * 0.30f); key(s, F_STAND_END, wx + dx * 0.60f, ty, wz + dz * 0.60f);
        s->f = F_REACH;
    }
    s->ped = ped; s->ticks = 0; s->mode = 1; s->jmp = 0; s->hang = 0; s->pad = 0; holster(s, ped, 1); s->hp = *(volatile i16*)(ped + 0x600); s->guard = 600;
}

static void try_start(u64 b, volatile State* s, u64 ped) {
    float dx = *(volatile float*)(ped + 0x4f0), dz = *(volatile float*)(ped + 0x4f8);
    float l2 = dx * dx + dz * dz;
    if (l2 < 1e-6f) { dx = *(volatile float*)(ped + 0x210); dz = *(volatile float*)(ped + 0x218); l2 = dx * dx + dz * dz; if (l2 < 1e-6f) return; }
    float il = 1.0f / sqrt_(l2); dx *= il; dz *= il;
    if (s->quick) { try_dir(b, s, ped, dx, dz); return; }
    const float C = 0.9211f, S = 0.3894f;                           /* also try +-23 degrees: a jump rarely points exactly at the wall */
    try_dir(b, s, ped, dx, dz); if (s->mode) return;
    try_dir(b, s, ped, dx * C - dz * S, dx * S + dz * C); if (s->mode) return;
    try_dir(b, s, ped, dx * C + dz * S, -dx * S + dz * C);
}

void __attribute__((noinline, used)) climb_tick_c(u64 ped) {
    u64 b = base(); volatile State* s = (volatile State*)(b + ST);
    if (s->cool) s->cool--;
    if (s->guard && ped == s->ped) {                                  /* no damage from the climb itself (wall impacts) */
        s->guard--; volatile i16* h = (volatile i16*)(ped + 0x600);
        if (*h > 0 && *h < s->hp) *h = (i16)s->hp;
    }
    if (s->mode) {
        if (ped != s->ped) return;                                  /* other peds: nothing */
        volatile float* P = (volatile float*)(ped + 0x1cc); volatile float* V = (volatile float*)(ped + 0x210);
        *(volatile u64*)(ped + 0x4f0) = 0; *(volatile u32*)(ped + 0x4f8) = 0;   /* stick input is ignored while climbing: the character keeps facing the wall */
        float ox, oy, oz, tx, ty, tz;
        float fe = s->vault ? F_VAULT_END : F_STAND_END;
        float pf0 = s->mode == 2 ? 28.0f : (s->f > fe ? fe : s->f);
        target(s, pf0, &ox, &oy, &oz);
        if (s->mode == 2) {                                         /* HANG: held still, hang clip ping-pongs, waits for Jump */
            s->hang++; s->guard = 300; s->f += s->pad ? -0.8f : 0.8f;
            if (s->f >= 54.0f) { s->f = 54.0f; s->pad = 1; } if (s->f <= (float)F_HANG) { s->f = (float)F_HANG; s->pad = 0; }
            if (s->hang <= 15) s->jmp = 0;
            else if (s->jmp) { s->jmp = 0; s->mode = 1; s->f = (float)F_PULL - 1.0f; s->ticks = 0; s->hang = 0; }   /* Jump again: pull up */
        } else {
            s->f += s->quick ? 1.3f : 0.8f; s->ticks++;
            if (!s->vault && s->quick && s->f >= 30.0f && s->f < 55.0f) s->f = 55.0f;   /* running climb: no hang, straight into the pull-up */
            else if (!s->vault && s->f >= (float)F_HANG && s->f < (float)F_PULL - 1.0f) { s->mode = 2; s->f = (float)F_HANG; s->pad = 0; s->hang = 0; s->jmp = 0; }
        }
        float pf = s->mode == 2 ? 28.0f : (s->f > fe ? fe : s->f);
        target(s, pf, &tx, &ty, &tz); ty += s->off; oy += s->off;
        float ex = tx - P[0], ey = ty - P[1], ez = tz - P[2];
        i16 hp = *(volatile i16*)(ped + 0x600);
        holster(s, ped, 1);
        if (s->ticks > 400 || hp <= 0 || *(volatile u64*)(ped + 0x648) || ex * ex + ey * ey + ez * ez > 2.25f || s->f > fe + 1.0f) { finish(s, ped); return; }   /* done / aborted */
        float k = 0.6f;                                             /* path speed + a soft pull towards the path: smooth, no stop-and-go */
        float vx = (tx - ox) + k * ex, vy = (ty - oy) + k * ey, vz = (tz - oz) + k * ez;
        float cl = 0.10f; if (vx > cl) vx = cl; if (vx < -cl) vx = -cl; if (vz > cl) vz = cl; if (vz < -cl) vz = -cl; if (vy > cl) vy = cl; if (vy < -cl) vy = -cl;
        V[0] = vx; V[1] = vy; V[2] = vz;                            /* m per tick */
        return;
    }
    s->jmp = 0;
    if (s->cool) return;
    float vy = *(volatile float*)(ped + 0x214);
    u32 wasg = s->pg; s->pg = *(volatile u32*)(ped + 0x4c0) != 0;
    if (vy > 0.08f && vy < 0.105f && wasg) s->air = 44;              /* the game's jump started (vy = 0.0978, then gravity): try for the next ~44 ticks */
    s->quick = 0;
    if (s->air) {
        s->air--;
        if (s->pg && s->air < 40) { s->air = 0; return; }            /* landed again */
        if (!(s->air & 1)) return;
    } else {                                                          /* running into a wall: climb without a jump */
        if (!s->pg) return;
        float hx = *(volatile float*)(ped + 0x210), hz = *(volatile float*)(ped + 0x218);
        if (hx * hx + hz * hz < 0.0036f) return;                     /* walking slowly: no */
        float dl = *(volatile float*)(ped + 0x4f0), dm = *(volatile float*)(ped + 0x4f8);
        if (dl * dl + dm * dm < 1e-6f || dl * hx + dm * hz < 0.0f) return;   /* the stick must push towards where we move */
        s->quick = 1;
    }
    if (*(volatile u64*)(ped + 0x648) || *(volatile i16*)(ped + 0x600) <= 0) return;
    if (local_ped(b, s) != ped) return;
    try_start(b, s, ped);
}

u32 __attribute__((noinline, used)) hook_anim(void* ped, float* ph, float* wt) {
    u64 b = base(); volatile State* s = (volatile State*)(b + ST);
    if (s->mode && (u64)ped == s->ped) { *wt = 1.0f; *ph = s->f * 0.125f; return CLIP; }
    return ((anim_t)(b + ANIM_ORIG))(ped, ph, wt);
}

u32 __attribute__((noinline, used)) hook_jump(u64 ped, u32 j, u32 dt) {
    u64 b = base(); volatile State* s = (volatile State*)(b + ST);
    if (j & 0xff) s->jmp = 1;
    return ((jump_t)(b + JUMP_ORIG))(ped, j, dt);
}

__asm__(
    ".section .text.first,\"ax\"\n.global hook_tick\n.type hook_tick,%function\nhook_tick:\n"
    "ldr w8,[x1,#8]\nldr x9,[x1]\nstr w8,[x0,#0x4f8]\nstr x9,[x0,#0x4f0]\n"      /* what the replaced 0x364ac8 does */
    "sub sp,sp,#0x2c0\nstp x29,x30,[sp]\n"
    "stp x0,x1,[sp,#16]\nstp x2,x3,[sp,#32]\nstp x4,x5,[sp,#48]\nstp x6,x7,[sp,#64]\nstp x8,x9,[sp,#80]\nstp x10,x11,[sp,#96]\nstp x12,x13,[sp,#112]\nstp x14,x15,[sp,#128]\nstp x16,x17,[sp,#144]\nstr x18,[sp,#160]\n"
    "stp q0,q1,[sp,#176]\nstp q2,q3,[sp,#208]\nstp q4,q5,[sp,#240]\nstp q6,q7,[sp,#272]\nstp q8,q9,[sp,#304]\nstp q10,q11,[sp,#336]\nstp q12,q13,[sp,#368]\nstp q14,q15,[sp,#400]\n"
    "stp q16,q17,[sp,#432]\nstp q18,q19,[sp,#464]\nstp q20,q21,[sp,#496]\nstp q22,q23,[sp,#528]\nstp q24,q25,[sp,#560]\nstp q26,q27,[sp,#592]\nstp q28,q29,[sp,#624]\nstp q30,q31,[sp,#656]\n"
    "bl climb_tick_c\n"
    "ldp q30,q31,[sp,#656]\nldp q28,q29,[sp,#624]\nldp q26,q27,[sp,#592]\nldp q24,q25,[sp,#560]\nldp q22,q23,[sp,#528]\nldp q20,q21,[sp,#496]\nldp q18,q19,[sp,#464]\nldp q16,q17,[sp,#432]\n"
    "ldp q14,q15,[sp,#400]\nldp q12,q13,[sp,#368]\nldp q10,q11,[sp,#336]\nldp q8,q9,[sp,#304]\nldp q6,q7,[sp,#272]\nldp q4,q5,[sp,#240]\nldp q2,q3,[sp,#208]\nldp q0,q1,[sp,#176]\n"
    "ldr x18,[sp,#160]\nldp x16,x17,[sp,#144]\nldp x14,x15,[sp,#128]\nldp x12,x13,[sp,#112]\nldp x10,x11,[sp,#96]\nldp x8,x9,[sp,#80]\nldp x6,x7,[sp,#64]\nldp x4,x5,[sp,#48]\nldp x2,x3,[sp,#32]\nldp x0,x1,[sp,#16]\n"
    "ldp x29,x30,[sp]\nadd sp,sp,#0x2c0\nret\n");

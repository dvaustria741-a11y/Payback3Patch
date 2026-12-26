/* Helmet shop, step 1 (Payback 3 v3.0.5 arm64, scripts/patch_helmet_shop.py).
 * The level loader (0x3d2630) calls SHOP_Init (0x3fddbc) right after the loc lists are filled. That call is redirected to hook_shop_init:
 * it appends ONE more shop to the loc lists, a copy of shop 0 moved by (SHOP_DX, SHOP_DZ) metres, then runs the real SHOP_Init.
 * Loc lists (read from the lib): pointer of type t at 0x455f8e0 + 8*t, count at 0x455f950 + 4*t, capacity at 0x455f988 + 4*t, 12 byte entries (x, y, z).
 *   10 Shop (counter spot, the player stands here)   11 ShopWeapon (first float = weapon id)   12 Shopkeeper (keeper position)   13 ShopkeeperFacing
 * The game asserts count[11] == count[10] and count[13] == count[12], so all four get one entry. Growing a list is done like the game does it
 * (capacity doubles, minimum 4, realloc = 0x5b5bc0). Entries are added after the level data is loaded and before SHOP_Init sizes its keeper table. */
typedef unsigned int u32; typedef unsigned long u64; typedef int i32;
const volatile u32 cfg_vaddr = 0;
#define LOC_PTR   0x455f8e0ul
#define LOC_CNT   0x455f950ul
#define LOC_CAP   0x455f988ul
#define REALLOC   0x5b5bc0ul
#define SHOP_INIT 0x3fddbcul
#define SHOP_DX   7.0f      /* metres east of shop 0 */
#define SHOP_DZ   0.0f
typedef void* (*realloc_t)(void*, u64);
typedef void (*void_fn)(void);

static inline u64 base(void) { u64 p; __asm__("adr %0, cfg_vaddr" : "=r"(p)); return p - cfg_vaddr; }

static float* loc_push(u64 b, int t) {
    float** pp = (float**)(b + LOC_PTR + 8 * (u64)t);
    i32* cnt = (i32*)(b + LOC_CNT + 4 * (u64)t);
    i32* cap = (i32*)(b + LOC_CAP + 4 * (u64)t);
    i32 n = *cnt;
    if (n >= *cap) {
        i32 nc = *cap * 2; if (nc < 4) nc = 4;
        float* np = (float*)((realloc_t)(b + REALLOC))(*pp, (u64)nc * 12);
        if (!np) return 0;
        *pp = np; *cap = nc;
    }
    *cnt = n + 1;
    return *pp + 3 * n;
}

void __attribute__((section(".text.first"), used)) hook_shop_init(void) {
    u64 b = base();
    i32* cnt = (i32*)(b + LOC_CNT);
    float** pp = (float**)(b + LOC_PTR);
    i32 n10 = cnt[10], n11 = cnt[11], n12 = cnt[12], n13 = cnt[13];
    if (n10 >= 1 && n10 == n11 && n12 >= 1 && n12 == n13) {
        float* s = pp[10]; float* wp = pp[11]; float* k = pp[12]; float* f = pp[13];
        /* already added in this level load (the last shop is shop 0 moved)? then do nothing */
        float lx = s[3 * (n10 - 1)], lz = s[3 * (n10 - 1) + 2];
        float dx = lx - (s[0] + SHOP_DX), dz = lz - (s[2] + SHOP_DZ);
        int done = (n10 > 1) && dx > -0.01f && dx < 0.01f && dz > -0.01f && dz < 0.01f;
        if (!done) {
            int bi = 0; float bd = 1e30f;                       /* keeper of shop 0: the nearest keeper to its counter spot */
            for (int i = 0; i < n12; i++) {
                float ex = k[3 * i] - s[0], ez = k[3 * i + 2] - s[2], d = ex * ex + ez * ez;
                if (d < bd) { bd = d; bi = i; }
            }
            float v[4][3];
            for (int j = 0; j < 3; j++) { v[0][j] = s[j]; v[1][j] = wp[j]; v[2][j] = k[3 * bi + j]; v[3][j] = f[3 * bi + j]; }
            float *a = loc_push(b, 10), *c = loc_push(b, 11), *d2 = loc_push(b, 12), *e = loc_push(b, 13);
            if (a && c && d2 && e) {
                a[0] = v[0][0] + SHOP_DX;  a[1] = v[0][1];  a[2] = v[0][2] + SHOP_DZ;
                c[0] = v[1][0];            c[1] = v[1][1];  c[2] = v[1][2];
                d2[0] = v[2][0] + SHOP_DX; d2[1] = v[2][1]; d2[2] = v[2][2] + SHOP_DZ;
                e[0] = v[3][0] + SHOP_DX;  e[1] = v[3][1];  e[2] = v[3][2] + SHOP_DZ;
            }
        }
    }
    ((void_fn)(b + SHOP_INIT))();
}

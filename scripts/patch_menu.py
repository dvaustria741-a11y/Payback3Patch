#!/usr/bin/env python3
"""Patch libpayback3.so (arm64) inside split_config.arm64_v8a.apk: adds a REMOVE GRAIN row to Options > Graphics.

New row (a type-35 cycler like the existing ones):  REMOVE GRAIN  (Off / On).
  * The table is built by a constructor hooked into init_array[0] (before any game code), and again lazily.
  * The Graphics page node (RELR pointer at 0x5c3090) is re-pointed to a copy of its row table built at
    startup in an extended .bss area (old 13 rows + the new row + the end row), so the original table is untouched. It lives right after .bss (p_memsz extended by one zero page, so reads past the end row are safe).
  * The row value is a u32 index in .bss; it is saved to / loaded from P3Patch.ini (the game's own file API,
    same folder as Payback.ini). Saved whenever the game saves Payback.ini (entry hook of fn 0x37e980).
  * Effect: patch_shaders.py leaves one sentinel float constant S in every shader that makes per-frame noise (motion-blur
    dither, shadow noise, indirect-light noise); a hook in front of both vkCreateShaderModule calls replaces it in the
    loaded SPIR-V with 1.0 (Off, stock noise) or 0.0 (On, all of that noise removed). Applies after a restart
    (shader modules are made at launch).
  * Row/value labels use phrase ids 0x2000.. served by a hook on the phrase lookup (0x2feb28); supersedes
    the small "120" hook from patch_fps.py (the "120" string is in the new table too).
All code goes in a new R+X PT_LOAD (the unused PT_NOTE header re-used, bytes appended to the file). Sites verified for v3.0.3 (versionCode 20) and v3.0.4 (versionCode 22).
SHARP IMAGE row (third new row, after RENDER DISTANCE): a type-35 Off / On cycler (same labels as REMOVE GRAIN). Its value (0 / 1) is kept in the third byte of the grain word of P3Patch.ini. The shader hook also replaces a second sentinel float (SENT_SHARP, written by patch_shaders.py into the Tonemap shaders) with the sharpen strength: 0.0 = Off (shaders behave exactly as before), 2.0 = On.
RENDER DISTANCE row (second new row, after REMOVE GRAIN): a type-39 slider 25..100 % (step 1, default 100, an int at the row's value pointer, same as Resolution (%)), applies live. Same idea as the AdarshMPro mod: a hook on
  the entry of the perspective-projection builder (fn with the `far < 50000` assert) scales the far plane: far' = min(far, max(min(far,50000)*pct/100, 10000)),
  so it never raises the far plane. The percent is stored in the second byte of the grain word of P3Patch.ini (0 / out of range = 100) (older files stay valid).
FPS BOOST row (fourth new row, after SHARP IMAGE, v3.0.4 only): a type-35 Off / On cycler. Its value (0 / 1) is kept in the fourth byte of the grain word of
  P3Patch.ini. Off = the stock shaders, bit-exact. On = scripts/patch_licm.py's replacement modules: the hook in front of vkCreateShaderModule looks the
  module up by (codeSize, FNV-1a hash of its words) in a table appended to this cave by patch_licm.py, mallocs a copy of the replacement, memcpys it in and
  points pCreateInfo->pCode / codeSize at the copy before the sentinel replacement loop runs. Applies after a restart. The table pointer slot is the first
  8 bytes of the cave (0 = no table, nothing is swapped); P3_LICM=0 removes the row and the swap code.
NO JITTER is linked to REMOVE GRAIN (v3.0.4): the game moves the camera by a sub-pixel jitter every frame; its amplitude is computed by one instruction (fmadd s1,s0,s2,s1 at 0x3a6f58).
  That instruction jumps to a hook in the cave (h_jit) which keeps the stock amplitude when REMOVE GRAIN is Off and forces it to 0 when On. The shader hook copies the grain index into a latch word
  (VAL_JIT) every time it runs, so the jitter follows the value the shaders were built with (the shaders only change after a restart, the latch makes the jitter agree with them). With the jitter 0 the
  TAA_frag_Opt shader must not use its jitter gate, patch_shaders.py blends to a plain bilinear upsample with the same sentinel S. P3_JITTER_LINK=0 disables this; P3_NO_JITTER=1 (old build-time switch,
  patch_no_jitter.py) leaves the amplitude at 0 always and this hook is not installed.
Env: P3_RUNTIME (default 1, 0 = off), P3_MENU_PARTS (hex mask for bisecting a crash, default df), P3_LICM (default 1, 0 = no FPS BOOST row).
"""
import os, struct, sys, zipfile

LIB = 'lib/arm64-v8a/libpayback3.so'

# ---- fixed addresses (v3.0.3 arm64) ------------------------------------------------------------
# The zero runs inside .rodata turned out to be real (sparse) data, so the code gets its own segment: the unused
# PT_NOTE program header (phdr #8) is turned into an R+X PT_LOAD at CAVE, backed by bytes appended to the file.
CAVE = 0x537C000                 # 16 KB aligned, just above the last .bss page
CAVE_MAX = 0x3000
PHDR_NOTE = 0x40 + 8 * 0x38
SEG_ALIGN = 0x4000
BSS_OLD_END = 0x537AE58          # p_vaddr 0x5d2400 + p_memsz 0x4da8a58
# Our data lives right after the old .bss end: [flags][grain][-][-] (16 bytes) then the 16-row table (384 bytes):
# header + 12 old rows + 1 new row + end row (type 34) + back-link row (type 1 -> parent page node).
# The back-link row sits right after the end row in the original data; the menu code follows it when the page opens,
# so it MUST be copied too (a zero row there = null parent = crash when opening Graphics).
# .bss is extended by one page (only p_memsz of the .bss PT_LOAD changes) so the table never crosses the segment end.
NROWS = 18                       # header + 12 old rows + REMOVE GRAIN + RENDER DISTANCE + SHARP IMAGE + end row + back-link row
BSS = BSS_OLD_END
BSS_TABLE = BSS + 0x10
MEMSZ_ADD = 0x1000
assert BSS % 8 == 0 and (BSS & 0xFFF) + 0x10 + 2 * NROWS * 24 + 0x300 <= 0x1000 + 0x1000
PHDR_LOAD3_MEMSZ = 0x40 + 3 * 0x38 + 0x28
DATA_DELTA = 0x5b7650 - 0x5bb650                          # vaddr -> file offset inside .data.rel.ro
NODE_PTR_FILEOFF = 0x5c3090 + DATA_DELTA   # RELR slot: file holds the unrelocated value
OLD_TABLE = 0x5c2e00
OLD_TERM = 0x5c2f38
OLD_TABLE2 = 0x5c37f0             # the in-game (pause menu) copy of the Graphics page
OLD_TERM2 = 0x5c3928
NODE_PTR2_FILEOFF = 0x5c3a80 + DATA_DELTA
BSS_TABLE2 = BSS_TABLE + NROWS * 24
FPS_OFF = 0x10 + 2 * NROWS * 24                              # saved Target FPS value (u32) after both tables
FPS_LOAD_CALL = 0x37edcc         # bl 0x181090 (fps value -> list index) in the Payback.ini loader
FPS_FN = 0x181090
FPS_IDX = 0x4273080              # Target FPS list index (row value pointer)
FPS_GET = 0x181034               # list index -> fps value
LOOKUP = 0x2feb28
SAVE_FN = 0x37e980
SHADER_CALLS = (0x166224, 0x166cd8)
PLT_CREATE_SHADER = 0x5b4b80
F_OPEN, F_READ, F_WRITE, F_CLOSE = 0x115368, 0x115690, 0x11805c, 0x1156b8

SENT_GRAIN = 0x7F8AB001          # NaN-pattern sentinel float written by patch_shaders.py (P3_RUNTIME=1)
CTOR0_ORIG = 0x5afb14             # first init_array entry (RELR slot at 0x5c92d0)
CTOR0_FILEOFF = 0x5c92d0 + (0x5b7650 - 0x5bb650)
MAGIC = 0x50335032               # "P3P2" (layout: magic, grain, fps = 12 bytes; the old 20-byte P3P1 file is ignored once)

# option table: (strings, shader constant S: 1.0 = stock noise, 0.0 = no noise)
GRAIN = ['Off', 'On']
GRAIN_S = [1.0, 0.0]
DEF_GRAIN = 0

ID_120 = 0x2000
ID_ROW = 0x2001
ID_OPT = 0x2010
ID_ROW2 = 0x2002
ROW_NAME = 'REMOVE GRAIN'
VAL_GRAIN = 4                    # offset of the row value (u32 index) in the data header
VAL_RD = 8                       # RENDER DISTANCE row value (u32 index) in the data header
VAL_JIT = 0x3F0                  # latched copy of the grain index for the jitter hook (zero-initialised .bss word, below the radio words at +0x400, above every table / row value)
JIT_SITE = None                  # v3.0.4: the jitter amplitude instruction (set by use_version)
JIT_ORIG, JIT_PREV, JIT_ZERO = 0x1F020401, 0x1E286800, 0x2F00E401   # fmadd s1,s0,s2,s1 ; fmaxnm s0,s0,s8 (before it) ; movi d1,#0
HAS_JIT = False
VAL_SHARP = 12                   # SHARP IMAGE row value (u32 index 0 / 1) in the data header (stored in the third byte of the grain word of P3Patch.ini)
SENT_SHARP = 0x7F8AB002          # NaN-pattern sentinel float (sharpen strength) written by patch_shaders.py (P3_RUNTIME=1)
SHARP = ['Off', 'On']
SHARP_S = [0.0, 2.0]             # strength K per index (0.0 = shaders do exactly what they did before)
ID_ROW3 = 0x2003
ID_ROW4 = 0x2004
ROW4_NAME = 'FPS BOOST'
LICM_MAGIC = 0x4D43494C            # 'LICM': marks a cave that has the FPS BOOST swap code (first 16 bytes of the cave: [u64 table offset][magic][0])
HAS_LICM = False                   # set by use_version (v3.0.4 and P3_LICM != 0)
VAL_LICM = 0                       # row value (u32 0 / 1) in the data header, set by use_version
ROW3_NAME = 'SHARP IMAGE'
ROW2_NAME = 'Render Distance'
RD_MIN, RD_MAX = 25, 100   # 25% of the 40000 far plane = 10000: the sky dome (~4.2km) and the sun must stay inside it
RD_DATA = 1 | (RD_MAX << 8) | (RD_MIN << 16) | (RD_MAX << 24)   # slider data: step, max, min, default (same layout as the Resolution (%) row)
PROJ_SIG = bytes.fromhex('e923016dfd7b02a9fd83009108008a522a40201e68e8a8720101271e6020211e')   # bytes at PROJ_FN+4 (same in v3.0.3 / v3.0.4)
PROJ_FIRST = 0xFC1D0FEA          # str d10,[sp,#-0x30]!  (displaced by the hook)
# Object draw-distance hook: entry of the per-object batch adder (OBJ_AddToBatchInternal, v3.0.4 only; x2 = OBJECT*).
OBJ_FIRST = 0xD10643FF           # sub sp,sp,#0x190 (displaced by the hook)
OBJ_SIGWORDS = (0xD10643FF, 0x6D112BEB, 0x6D1223E9)           # first words of the function (checked)
OBJ_R_MAX = 15.0                 # metres: only objects whose bounding sphere is this small are ever culled (props, trees, cars, people)
OBJ_D0, OBJ_D100 = 150.0, 1500.0 # draw distance (m, from sphere edge) at slider 25 % and at 99 % (100 % = off)


# ---- tiny AArch64 encoder -----------------------------------------------------------------------
def u32(x): return x & 0xFFFFFFFF

def movz_w(rd, imm, lsl=0): return 0x52800000 | ((lsl // 16) << 21) | (imm << 5) | rd
def movk_w(rd, imm, lsl=0): return 0x72800000 | ((lsl // 16) << 21) | (imm << 5) | rd
def mov_x(rd, rm): return 0xAA0003E0 | (rm << 16) | rd
def add_x_i(rd, rn, imm): assert 0 <= imm < 4096; return 0x91000000 | (imm << 10) | (rn << 5) | rd
def add_w_i(rd, rn, imm): assert 0 <= imm < 4096; return 0x11000000 | (imm << 10) | (rn << 5) | rd
def add_x_lsl(rd, rn, rm, sh): return 0x8B000000 | (rm << 16) | (sh << 10) | (rn << 5) | rd
def subs_w_i(rd, rn, imm): return 0x71000000 | (imm << 10) | (rn << 5) | rd
def subs_x_i(rd, rn, imm): return 0xF1000000 | (imm << 10) | (rn << 5) | rd
def cmp_w_i(rn, imm): return subs_w_i(31, rn, imm)
def cmp_w(rn, rm): return 0x6B00001F | (rm << 16) | (rn << 5)
def ldr_x(rt, rn, off): assert off % 8 == 0; return 0xF9400000 | ((off // 8) << 10) | (rn << 5) | rt
def str_x(rt, rn, off): assert off % 8 == 0; return 0xF9000000 | ((off // 8) << 10) | (rn << 5) | rt
def ldr_w(rt, rn, off): assert off % 4 == 0; return 0xB9400000 | ((off // 4) << 10) | (rn << 5) | rt
def str_w(rt, rn, off): assert off % 4 == 0; return 0xB9000000 | ((off // 4) << 10) | (rn << 5) | rt
def ldr_x_post(rt, rn, imm): return 0xF8400400 | ((imm & 0x1FF) << 12) | (rn << 5) | rt
def str_x_pre(rt, rn, imm): return 0xF8000C00 | ((imm & 0x1FF) << 12) | (rn << 5) | rt
def ldr_w_post(rt, rn, imm): return 0xB8400400 | ((imm & 0x1FF) << 12) | (rn << 5) | rt
def str_x_post(rt, rn, imm): return 0xF8000400 | ((imm & 0x1FF) << 12) | (rn << 5) | rt
def stur_w(rt, rn, imm): return 0xB8000000 | ((imm & 0x1FF) << 12) | (rn << 5) | rt
def ldr_w_reg_lsl2(rt, rn, rm): return 0xB8607800 | (rm << 16) | (rn << 5) | rt
def stp_pre(rt, rt2, rn, off): return 0xA9800000 | (((off // 8) & 0x7F) << 15) | (rt2 << 10) | (rn << 5) | rt
def ldp_post(rt, rt2, rn, off): return 0xA8C00000 | (((off // 8) & 0x7F) << 15) | (rt2 << 10) | (rn << 5) | rt
def stp_off(rt, rt2, rn, off): return 0xA9000000 | (((off // 8) & 0x7F) << 15) | (rt2 << 10) | (rn << 5) | rt
def ldp_off(rt, rt2, rn, off): return 0xA9400000 | (((off // 8) & 0x7F) << 15) | (rt2 << 10) | (rn << 5) | rt
def lsr_x(rd, rn, sh): return 0xD3400000 | (sh << 16) | (63 << 10) | (rn << 5) | rd
def tbnz_w(rt, bit, t):
    return lambda pc, L: 0x37000000 | (bit << 19) | ((((Asm._t(L, t) - pc) // 4) & 0x3FFF) << 5) | rt
def and_w_ff(rd, rn): return 0x12001C00 | (rn << 5) | rd                       # and wd,wn,#0xff
def ubfx_w(rd, rn, lsb, width): return 0x53000000 | (lsb << 16) | ((lsb + width - 1) << 10) | (rn << 5) | rd
def orr_w_lsl(rd, rn, rm, sh): return 0x2A000000 | (rm << 16) | (sh << 10) | (rn << 5) | rd
def scvtf_s_w(sd, wn): return 0x1E220000 | (wn << 5) | sd
def fmul_s(sd, sn, sm): return 0x1E200800 | (sm << 16) | (sn << 5) | sd
def fminnm_s(sd, sn, sm): return 0x1E207800 | (sm << 16) | (sn << 5) | sd
def fmaxnm_s(sd, sn, sm): return 0x1E206800 | (sm << 16) | (sn << 5) | sd
def ldr_s(st, rn, off): assert off % 4 == 0; return 0xBD400000 | ((off // 4) << 10) | (rn << 5) | st
def fadd_s(sd, sn, sm): return 0x1E202800 | (sm << 16) | (sn << 5) | sd
def fsub_s(sd, sn, sm): return 0x1E203800 | (sm << 16) | (sn << 5) | sd
def fmadd_s(sd, sn, sm, sa): return 0x1F000000 | (sm << 16) | (sa << 10) | (sn << 5) | sd     # sd = sa + sn*sm
def fcmp_s(sn, sm): return 0x1E202000 | (sm << 16) | (sn << 5)
def fcmp_zero_s(sn): return 0x1E202008 | (sn << 5)
def eor_w(rd, rn, rm): return 0x4A000000 | (rm << 16) | (rn << 5) | rd
def mul_w(rd, rn, rm): return 0x1B007C00 | (rm << 16) | (rn << 5) | rd                  # madd wd, wn, wm, wzr
def cmp_x(rn, rm): return 0xEB00001F | (rm << 16) | (rn << 5)
def mov_w(rd, rm): return 0x2A0003E0 | (rm << 16) | rd
RET = 0xD65F03C0
MOV_FP = 0x910003FD                                 # add x29, sp, #0
NOP = 0xD503201F


class Asm:
    def __init__(self, base):
        self.base = base; self.items = []; self.labels = {}
    @property
    def pc(self): return self.base + 4 * len(self.items)
    def label(self, n): assert n not in self.labels; self.labels[n] = self.pc
    def w(self, v): self.items.append(v)
    def ref(self, fn): self.items.append(fn)       # fn(pc, labels) -> word
    def b(self, t): self.ref(lambda pc, L, t=t: 0x14000000 | (((self._t(L, t) - pc) // 4) & 0x3FFFFFF))
    def bl(self, t): self.ref(lambda pc, L, t=t: 0x94000000 | (((self._t(L, t) - pc) // 4) & 0x3FFFFFF))
    def bcond(self, cond, t): self.ref(lambda pc, L, t=t: 0x54000000 | ((((self._t(L, t) - pc) // 4) & 0x7FFFF) << 5) | cond)
    def cbz(self, rt, t): self.ref(lambda pc, L, t=t: 0xB4000000 | ((((self._t(L, t) - pc) // 4) & 0x7FFFF) << 5) | rt)
    def cbnz(self, rt, t): self.ref(lambda pc, L, t=t: 0xB5000000 | ((((self._t(L, t) - pc) // 4) & 0x7FFFF) << 5) | rt)
    def cbz_w(self, rt, t): self.ref(lambda pc, L, t=t: 0x34000000 | ((((self._t(L, t) - pc) // 4) & 0x7FFFF) << 5) | rt)
    def cbnz_w(self, rt, t): self.ref(lambda pc, L, t=t: 0x35000000 | ((((self._t(L, t) - pc) // 4) & 0x7FFFF) << 5) | rt)
    def adr(self, rd, t):
        def f(pc, L, t=t):
            d = self._t(L, t) - pc
            assert -(1 << 20) <= d < (1 << 20)
            return 0x10000000 | ((d & 3) << 29) | (((d >> 2) & 0x7FFFF) << 5) | rd
        self.ref(f)
    def adrp(self, rd, target):
        def f(pc, L, target=target):
            delta = ((target & ~0xFFF) - (pc & ~0xFFF)) >> 12
            return 0x90000000 | ((delta & 3) << 29) | (((delta >> 2) & 0x7FFFF) << 5) | rd
        self.ref(f)
    def addr(self, rd, target):               # rd = target (page + low12)
        self.adrp(rd, target); self.w(add_x_i(rd, rd, target & 0xFFF))
    @staticmethod
    def _t(L, t): return L[t] if isinstance(t, str) else t
    def ldr_s_lit(self, rt, t):
        def f(pc, L, t=t):
            d = self._t(L, t) - pc
            assert d % 4 == 0 and -(1 << 20) <= d < (1 << 20)
            return 0x1C000000 | (((d // 4) & 0x7FFFF) << 5) | rt
        self.ref(f)
    def finish(self):
        out = []
        for i, it in enumerate(self.items):
            out.append(u32(it(self.base + 4 * i, self.labels)) if callable(it) else u32(it))
        return out


def f32bits(x): return struct.unpack('<I', struct.pack('<f', x))[0]


def build():
    """Returns (cave_bytes_dict, patches) as list of (vaddr, bytes) writes to the .so file image."""
    a = Asm(CAVE)
    if HAS_LICM:                                         # fixed slot at the cave start (patch_licm.py fills it)
        a.label('licm_off'); a.w(0); a.w(0); a.w(LICM_MAGIC); a.w(0)
    # ======================= ensure_loaded =======================
    a.label('ensure')
    a.w(stp_pre(29, 30, 31, -0x50)); a.w(MOV_FP)
    a.w(stp_off(19, 20, 31, 0x10)); a.w(stp_off(21, 22, 31, 0x20))
    a.addr(19, BSS)
    a.w(ldr_w(8, 19, 0)); a.ref(tbnz_w(8, 0, 'ens_done'))            # bit0 = loaded
    a.w(add_w_i(8, 8, 1)); a.w(str_w(8, 19, 0))
    a.w(movz_w(8, DEF_GRAIN)); a.w(str_w(8, 19, VAL_GRAIN))
    a.w(movz_w(8, RD_MAX)); a.w(str_w(8, 19, VAL_RD))
    a.bl('build_table')
    # read P3Patch.ini (12 bytes: magic, grain, fps) into a stack buffer at sp+0x30
    a.adr(0, 'fname'); a.w(movz_w(1, 2)); a.bl(F_OPEN); a.cbz(0, 'ens_done')
    a.w(mov_x(20, 0))
    a.w(add_x_i(1, 31, 0x30)); a.w(movz_w(2, 12)); a.bl(F_READ)
    a.w(cmp_w_i(0, 1)); a.bcond(1, 'ens_close')
    a.w(ldr_w(8, 31, 0x30)); a.w(movz_w(9, MAGIC & 0xFFFF)); a.w(movk_w(9, MAGIC >> 16, 16))
    a.w(cmp_w(8, 9)); a.bcond(1, 'ens_close')
    a.w(ldr_w(8, 31, 0x30 + VAL_GRAIN))
    a.w(and_w_ff(9, 8)); a.w(cmp_w_i(9, len(GRAIN))); a.bcond(2, 'skip_grain')   # b.hs
    a.w(str_w(9, 19, VAL_GRAIN)); a.label('skip_grain')
    a.w(ubfx_w(9, 8, 8, 8)); a.w(0x51000000 | (RD_MIN << 10) | (9 << 5) | 10); a.w(cmp_w_i(10, RD_MAX - RD_MIN + 1)); a.bcond(2, 'skip_rd')   # sub w10,w9,#10 ; b.hs
    a.w(str_w(9, 19, VAL_RD)); a.label('skip_rd')
    a.w(ubfx_w(9, 8, 16, 8)); a.w(cmp_w_i(9, len(SHARP))); a.bcond(2, 'skip_sharp')   # b.hs
    a.w(str_w(9, 19, VAL_SHARP)); a.label('skip_sharp')
    if HAS_LICM:
        a.w(ubfx_w(9, 8, 24, 8)); a.w(cmp_w_i(9, len(GRAIN))); a.bcond(2, 'skip_licm')   # b.hs
        a.w(str_w(9, 19, VAL_LICM)); a.label('skip_licm')
    a.w(ldr_w(8, 31, 0x38))
    if HAS_LICM:
        a.w(ubfx_w(9, 8, 31, 1)); a.w(str_w(9, 19, VAL_SHON)); a.w(ubfx_w(8, 8, 0, 31))   # bit 31 of the fps word = SHADOWS Off
    a.w(str_w(8, 19, FPS_OFF))
    a.label('ens_close'); a.w(mov_x(0, 20)); a.bl(F_CLOSE)
    a.label('ens_done')
    a.w(ldp_off(19, 20, 31, 0x10)); a.w(ldp_off(21, 22, 31, 0x20)); a.w(ldp_post(29, 30, 31, 0x50)); a.w(RET)

    # ======================= build_table (leaf, idempotent, no libc) =======================
    a.label('build_table')
    a.addr(11, BSS)
    a.w(ldr_w(8, 11, 0)); a.ref(tbnz_w(8, 1, 'bt_ret'))             # bit1 = table built
    a.w(add_w_i(8, 8, 2)); a.w(str_w(8, 11, 0))
    for sfx, src, term, dst in (('', OLD_TABLE, OLD_TERM, BSS_TABLE), ('2', OLD_TABLE2, OLD_TERM2, BSS_TABLE2)):
        a.addr(12, src); a.addr(13, dst)
        a.w(movz_w(8, 39))                       # header + 12 rows = 312 bytes = 39 qwords
        a.label('cp' + sfx); a.w(ldr_x_post(9, 12, 8)); a.w(str_x_post(9, 13, 8)); a.w(subs_w_i(8, 8, 1)); a.bcond(1, 'cp' + sfx)
        if HAS_LICM:
            a.addr(14, dst); a.adr(8, 'opt_shadow'); a.w(str_x(8, 14, ROW_P1))   # stock Shadows row (0xf3f): option list + Off
        a.w(movz_w(8, 35)); a.w(str_w(8, 13, 0))                   # the new row: type 35 cycler
        a.w(movz_w(8, ID_ROW)); a.w(str_w(8, 13, 4))
        a.adr(8, 'opt_grain'); a.w(str_x(8, 13, 8))
        a.w(add_x_i(8, 11, VAL_GRAIN)); a.w(str_x(8, 13, 16))
        a.w(movz_w(8, 39)); a.w(str_w(8, 13, 24))                  # second new row: Render Distance (type 39 slider)
        a.w(movz_w(8, ID_ROW2)); a.w(str_w(8, 13, 28))
        a.w(movz_w(8, RD_DATA & 0xFFFF)); a.w(movk_w(8, RD_DATA >> 16, 16)); a.w(str_x(8, 13, 32))   # u32 data, upper half zero
        a.w(add_x_i(8, 11, VAL_RD)); a.w(str_x(8, 13, 40))
        a.w(movz_w(8, 35)); a.w(str_w(8, 13, 48))                  # third new row: SHARP IMAGE (type 35 cycler, same Off / On labels)
        a.w(movz_w(8, ID_ROW3)); a.w(str_w(8, 13, 52))
        a.adr(8, 'opt_grain'); a.w(str_x(8, 13, 56))
        a.w(add_x_i(8, 11, VAL_SHARP)); a.w(str_x(8, 13, 64))
        if HAS_LICM:
            a.w(movz_w(8, 35)); a.w(str_w(8, 13, 72))                  # fourth new row: FPS BOOST (type 35 cycler, same Off / On labels)
            a.w(movz_w(8, ID_ROW4)); a.w(str_w(8, 13, 76))
            a.adr(8, 'opt_grain'); a.w(str_x(8, 13, 80))
            a.w(add_x_i(8, 11, VAL_LICM)); a.w(str_x(8, 13, 88))
        a.addr(9, term)
        endoff = 72 + (24 if HAS_LICM else 0)
        for q in range(6):                       # end row (type 34) + the back-link row (type 1 -> parent node) that follows it
            a.w(ldr_x(10, 9, 8 * q)); a.w(str_x(10, 13, endoff + 8 * q))
    a.label('bt_ret'); a.w(RET)

    # ======================= init_array constructor: build the table before anything runs =======================
    a.label('h_ctor')
    a.w(stp_pre(29, 30, 31, -0x40)); a.w(MOV_FP)
    a.w(stp_off(0, 1, 31, 0x10)); a.w(str_x(2, 31, 0x20))
    a.bl('build_table')
    a.w(ldp_off(0, 1, 31, 0x10)); a.w(ldr_x(2, 31, 0x20)); a.w(ldp_post(29, 30, 31, 0x40))
    a.b(CTOR0_ORIG)

    # ======================= save_cfg =======================
    a.label('save_cfg')
    a.w(stp_pre(29, 30, 31, -0x40)); a.w(MOV_FP); a.w(stp_off(19, 20, 31, 0x10))
    a.bl('ensure')
    a.addr(19, BSS)
    a.w(movz_w(8, MAGIC & 0xFFFF)); a.w(movk_w(8, MAGIC >> 16, 16)); a.w(str_w(8, 31, 0x20))
    a.w(ldr_w(0, 19, FPS_OFF)); a.w(ldr_w(8, 19, 0)); a.ref(tbnz_w(8, 2, 'sv_live'))     # bit2 = game's load already applied
    a.b('sv_fps')
    a.label('sv_live'); a.addr(8, FPS_IDX); a.w(ldr_w(0, 8, 0)); a.bl(FPS_GET)
    a.label('sv_fps'); a.w(str_w(0, 31, 0x28)); a.w(str_w(0, 19, FPS_OFF))
    if HAS_LICM:
        a.w(ldr_w(9, 19, VAL_SHON)); a.w(ldr_w(10, 19, 0)); a.ref(tbnz_w(10, 2, 'sv_shl')); a.b('sv_sh')
        a.label('sv_shl'); a.addr(10, VAR); a.w(ldr_w(10, 10, 0)); a.w(cmp_w_i(10, 4)); a.w(0x1A9F17E9)   # cset w9,eq
        a.label('sv_sh'); a.w(ldr_w(10, 31, 0x28)); a.w(orr_w_lsl(10, 10, 9, 31)); a.w(str_w(10, 31, 0x28))
    a.w(ldr_w(8, 19, VAL_GRAIN)); a.w(ldr_w(9, 19, VAL_RD)); a.w(orr_w_lsl(8, 8, 9, 8))
    a.w(ldr_w(9, 19, VAL_SHARP)); a.w(orr_w_lsl(8, 8, 9, 16))
    if HAS_LICM: a.w(ldr_w(9, 19, VAL_LICM)); a.w(orr_w_lsl(8, 8, 9, 24))
    a.w(str_w(8, 31, 0x20 + VAL_GRAIN))
    a.adr(0, 'fname'); a.w(movz_w(1, 3)); a.bl(F_OPEN); a.cbz(0, 'sv_done')
    a.w(mov_x(20, 0)); a.w(add_x_i(1, 31, 0x20)); a.w(movz_w(2, 12)); a.bl(F_WRITE)
    a.w(mov_x(0, 20)); a.bl(F_CLOSE)
    a.label('sv_done'); a.w(ldp_off(19, 20, 31, 0x10)); a.w(ldp_post(29, 30, 31, 0x40)); a.w(RET)

    # ======================= hook: SAVE_FN entry =======================
    a.label('h_save')
    a.w(stp_pre(29, 30, 31, -0x50))
    a.w(stp_off(0, 1, 31, 0x10)); a.w(stp_off(2, 3, 31, 0x20)); a.w(stp_off(4, 5, 31, 0x30)); a.w(stp_off(6, 7, 31, 0x40))
    a.bl('save_cfg')
    a.w(ldp_off(0, 1, 31, 0x10)); a.w(ldp_off(2, 3, 31, 0x20)); a.w(ldp_off(4, 5, 31, 0x30)); a.w(ldp_off(6, 7, 31, 0x40))
    a.w(ldp_post(29, 30, 31, 0x50))
    a.w(stp_pre(29, 30, 31, -0x40))                     # displaced first instruction of SAVE_FN
    a.b(SAVE_FN + 4)

    # ======================= hook: Target FPS restore (replaces bl FPS_FN in the Payback.ini loader) =======================
    a.label('h_fps')
    a.w(stp_pre(29, 30, 31, -0x20)); a.w(MOV_FP); a.w(str_w(0, 31, 0x10))
    a.bl('ensure')
    a.addr(8, BSS)
    a.w(ldr_w(9, 8, FPS_OFF)); a.w(ldr_w(10, 8, 0)); a.w(0x321E0000 | (10 << 5) | 10); a.w(str_w(10, 8, 0))   # orr w10,w10,#4
    a.w(ldr_w(0, 31, 0x10)); a.cbz_w(9, 'hf_done'); a.w(0x2A0003E0 | (9 << 16))                                 # mov w0,w9
    a.label('hf_done'); a.w(ldp_post(29, 30, 31, 0x20)); a.b(FPS_FN)

    if HAS_LICM:
        # ======================= SHADOWS Off =======================
        # loader (0x37fd7c "str w8,[x21,#0x1dc]"): the game clamps the saved Shadows value to 1..3; P3Patch.ini bit says Off -> 4
        a.label('h_shload')
        a.w(stp_pre(29, 30, 31, -0x60)); a.w(MOV_FP)
        a.w(stp_off(0, 1, 31, 0x10)); a.w(stp_off(2, 3, 31, 0x20)); a.w(stp_off(4, 5, 31, 0x30)); a.w(stp_off(6, 7, 31, 0x40)); a.w(stp_off(8, 9, 31, 0x50))
        a.bl('ensure')
        a.w(ldp_off(0, 1, 31, 0x10)); a.w(ldp_off(2, 3, 31, 0x20)); a.w(ldp_off(4, 5, 31, 0x30)); a.w(ldp_off(6, 7, 31, 0x40)); a.w(ldp_off(8, 9, 31, 0x50))
        a.w(ldp_post(29, 30, 31, 0x60))
        a.addr(16, BSS); a.w(ldr_w(16, 16, VAL_SHON)); a.cbz_w(16, 'hl_keep'); a.w(movz_w(8, 4))
        a.label('hl_keep'); a.w(str_w(8, 21, 0x1DC)); a.b(LOAD + 4)
        # apply function (0x181794 / 0x181798): the flag==0 path clamps the value to <= 1; keep 4 (Off)
        a.label('h_shclamp')
        a.w(cmp_w_i(8, 4)); a.bcond(0, 'hc_end')
        a.w(CLAMP_W0); a.w(CLAMP_W1)
        a.label('hc_end'); a.b(CLAMP + 8)
        # OBJ_AddToShadowMap entry (void): no shadow casters are queued when Off was latched at start-up
        a.label('h_shskip')
        a.addr(16, BSS); a.w(ldr_w(16, 16, VAL_SHON)); a.cbz_w(16, 'hk_run'); a.w(RET)
        a.label('hk_run'); a.w(ADD_WORD); a.b(ADD + 4)

    # ======================= hook: before vkCreateShaderModule =======================
    a.label('h_shader')
    a.w(stp_pre(29, 30, 31, -0x50)); a.w(MOV_FP)
    a.w(stp_off(0, 1, 31, 0x10)); a.w(stp_off(2, 3, 31, 0x20))
    a.bl('ensure')
    if HAS_LICM and PARTS & 0x80:
        a.w(ldr_x(0, 31, 0x18)); a.bl('licm_swap')       # FPS BOOST On: pCreateInfo -> a malloc'd copy of the replacement module (or unchanged)
    a.w(ldr_x(1, 31, 0x18))                              # x1 = VkShaderModuleCreateInfo*
    a.w(ldr_x(9, 1, 0x20)); a.w(ldr_x(10, 1, 0x18)); a.w(lsr_x(10, 10, 2))
    a.cbz(9, 'hs_done'); a.cbz(10, 'hs_done')
    a.addr(11, BSS)
    a.w(ldr_w(12, 11, VAL_GRAIN))
    if HAS_JIT: a.w(str_w(12, 11, VAL_JIT))               # latch: the jitter hook follows the setting the shaders are built with
    a.adr(13, 'tab_grain'); a.w(ldr_w_reg_lsl2(12, 13, 12))   # w12 = S for the chosen index
    a.w(movz_w(14, SENT_GRAIN & 0xFFFF)); a.w(movk_w(14, SENT_GRAIN >> 16, 16))
    a.w(ldr_w(13, 11, VAL_SHARP)); a.adr(15, 'tab_sharp'); a.w(ldr_w_reg_lsl2(13, 15, 13))   # w13 = sharpen strength for the chosen index
    a.w(movz_w(17, SENT_SHARP & 0xFFFF)); a.w(movk_w(17, SENT_SHARP >> 16, 16))
    a.label('hs_loop')
    a.w(ldr_w_post(16, 9, 4))
    a.w(cmp_w(16, 14)); a.bcond(1, 'hs_chk2'); a.w(stur_w(12, 9, -4)); a.b('hs_next')
    a.label('hs_chk2'); a.w(cmp_w(16, 17)); a.bcond(1, 'hs_next'); a.w(stur_w(13, 9, -4))
    a.label('hs_next'); a.w(subs_x_i(10, 10, 1)); a.bcond(1, 'hs_loop')
    a.label('hs_done')
    a.w(ldp_off(0, 1, 31, 0x10)); a.w(ldp_off(2, 3, 31, 0x20)); a.w(ldp_post(29, 30, 31, 0x50))
    a.b(PLT_CREATE_SHADER)

    if HAS_LICM:
        # ======================= licm_swap(x0 = VkShaderModuleCreateInfo*) =======================
        # Table (patch_licm.py): [u32 count][u32 bytes][8 pad], then count x {u32 codeSize, u32 fnv1a, u32 newSize, u32 offset from table start}.
        a.label('licm_swap')
        a.w(stp_pre(29, 30, 31, -0x60)); a.w(MOV_FP)
        a.w(stp_off(19, 20, 31, 0x10)); a.w(stp_off(21, 22, 31, 0x20)); a.w(stp_off(23, 24, 31, 0x30))
        a.w(mov_x(19, 0))
        a.addr(8, BSS); a.w(ldr_w(9, 8, VAL_LICM)); a.w(ldr_w(10, 8, VAL_SHON)); a.w(orr_w_lsl(9, 9, 10, 0)); a.cbz_w(9, 'ls_done')   # both Off: stock shaders
        a.adr(8, 'licm_off'); a.w(ldr_x(9, 8, 0)); a.cbz(9, 'ls_done'); a.w(add_x_lsl(20, 8, 9, 0))   # x20 = table (0 = none appended)
        a.w(ldr_x(21, 19, 0x20)); a.w(ldr_x(22, 19, 0x18)); a.cbz(21, 'ls_done'); a.cbz(22, 'ls_done')   # x21 = pCode, x22 = codeSize
        a.w(ldr_w(24, 20, 0)); a.w(add_x_i(23, 20, 16))                                   # x24 = entries left, x23 = entry
        a.label('ls_loop'); a.cbz_w(24, 'ls_done')
        a.w(ldr_w(11, 23, 0)); a.w(cmp_x(22, 11)); a.bcond(1, 'ls_next')                  # size differs
        a.w(mov_x(0, 21)); a.w(lsr_x(1, 22, 2)); a.bl('licm_hash')
        a.w(ldr_w(11, 23, 4)); a.w(cmp_w(0, 11)); a.bcond(0, 'ls_found')                  # same size and hash: this module
        a.label('ls_next'); a.w(add_x_i(23, 23, 16)); a.w(subs_w_i(24, 24, 1)); a.b('ls_loop')
        a.label('ls_found')
        a.w(ldr_w(12, 23, 8)); a.addr(11, BSS); a.ref(tbnz_w(12, 31, 'ls_sh'))          # bit 31 of the size: SHADOWS Off variant (gated by SHADOWS), else FPS BOOST
        a.w(ldr_w(11, 11, VAL_LICM)); a.b('ls_gate')
        a.label('ls_sh'); a.w(ldr_w(11, 11, VAL_SHON))
        a.label('ls_gate'); a.cbz_w(11, 'ls_next')                                          # gate Off: keep looking (a LICM entry may follow the shadow entry)
        a.w(ubfx_w(22, 12, 0, 31)); a.w(ldr_w(11, 23, 12)); a.w(add_x_lsl(21, 20, 11, 0))   # x22 = new size, x21 = replacement
        a.w(mov_x(0, 22)); a.bl(PLT_MALLOC); a.cbz(0, 'ls_done')                           # malloc failed: keep the stock module
        a.w(mov_x(23, 0)); a.w(mov_x(1, 21)); a.w(mov_x(2, 22)); a.bl(PLT_MEMCPY)
        a.w(str_x(22, 19, 0x18)); a.w(str_x(23, 19, 0x20))                                 # codeSize, pCode
        a.label('ls_done')
        a.w(ldp_off(19, 20, 31, 0x10)); a.w(ldp_off(21, 22, 31, 0x20)); a.w(ldp_off(23, 24, 31, 0x30)); a.w(ldp_post(29, 30, 31, 0x60)); a.w(RET)
        # licm_hash(x0 = words, x1 = count) -> w0 = FNV-1a over the u32 words (leaf; x0-x2, x8, x9 only)
        a.label('licm_hash')
        a.w(movz_w(8, 0x9DC5)); a.w(movk_w(8, 0x811C, 16)); a.w(movz_w(9, 0x0193)); a.w(movk_w(9, 0x0100, 16))
        a.label('lh_loop'); a.w(ldr_w_post(2, 0, 4)); a.w(eor_w(8, 8, 2)); a.w(mul_w(8, 8, 9)); a.w(subs_x_i(1, 1, 1)); a.bcond(1, 'lh_loop')
        a.w(mov_w(0, 8)); a.w(RET)

    # ======================= hook: perspective projection builder entry (RENDER DISTANCE) =======================
    a.label('h_proj')
    a.addr(9, BSS)
    a.w(ldr_w(10, 9, VAL_RD))                                 # w10 = percent (0 before the first load = off)
    a.w(0x51000000 | (RD_MIN << 10) | (10 << 5) | 11); a.w(cmp_w_i(11, RD_MAX - RD_MIN)); a.bcond(2, 'hp_done')   # sub w11,w10,#10 ; <10 or >=100: leave alone
    a.w(scvtf_s_w(4, 10))                                     # s4 = pct
    a.ldr_s_lit(5, 'c_50000'); a.w(fminnm_s(5, 3, 5))         # s5 = min(far, 50000)
    a.w(fmul_s(5, 5, 4)); a.ldr_s_lit(4, 'c_001'); a.w(fmul_s(5, 5, 4))   # s5 = that * pct / 100
    a.ldr_s_lit(4, 'c_floor'); a.w(fmaxnm_s(5, 5, 4))         # floor 10000 (below ~4.5km the sky dome and the sun get clipped)
    a.w(fminnm_s(3, 3, 5))                                    # far = min(far, s5): never raised
    a.label('hp_done')
    a.w(PROJ_FIRST)                                           # displaced first instruction
    a.b(PROJ_FN + 4)

    # ======================= hook: camera jitter amplitude (NO JITTER, linked to REMOVE GRAIN; v3.0.4) =======================
    # x8 / x9 are live here (used by the code after the site); x10 / w11 are free. Stock: s1 = A = t * s2 + 1.5, then s1 scales both jitter table values.
    if HAS_JIT:
        a.label('h_jit')
        a.w(JIT_ORIG)                                         # displaced instruction (fmadd s1,s0,s2,s1)
        a.addr(10, BSS); a.w(ldr_w(11, 10, VAL_JIT)); a.cbz_w(11, 'hj_done')
        a.w(JIT_ZERO)                                         # REMOVE GRAIN On: amplitude 0 -> the picture does not move between frames
        a.label('hj_done'); a.b(JIT_SITE + 4)

    # ======================= hook: object draw distance (OBJ_AddToBatchInternal entry, v3.0.4) =======================
    # Slider < 100 %: objects whose bounding sphere radius is <= OBJ_R_MAX (small props, trees, cars, people; never buildings) are not
    # added to any draw batch once their sphere edge is farther from the camera than D = D0 + (pct-25) * K metres. x2 = OBJECT*
    # (matrix translation at +0xa8, sphere radius at +0x8c4); camera position is the vec3 global CAM. Only scratch regs (x9-x12, s16-s21).
    if OBJ_FN:
        a.label('h_obj')
        a.addr(9, BSS)
        a.w(ldr_w(10, 9, VAL_RD))
        a.w(0x51000000 | (RD_MIN << 10) | (10 << 5) | 11); a.w(cmp_w_i(11, RD_MAX - RD_MIN)); a.bcond(2, 'ho_orig')   # pct < 25 or >= 100: off
        a.w(ldr_s(16, 2, 0x8C4)); a.w(fcmp_zero_s(16)); a.bcond(9, 'ho_orig')            # radius <= 0 (unset): leave alone
        a.ldr_s_lit(17, 'c_rmax'); a.w(fcmp_s(16, 17)); a.bcond(8, 'ho_orig')            # radius > max (or NaN): leave alone
        a.addr(12, CAM)
        a.w(ldr_s(18, 2, 0xA8)); a.w(ldr_s(19, 12, 0)); a.w(fsub_s(18, 18, 19))
        a.w(ldr_s(19, 2, 0xAC)); a.w(ldr_s(20, 12, 4)); a.w(fsub_s(19, 19, 20))
        a.w(ldr_s(20, 2, 0xB0)); a.w(ldr_s(21, 12, 8)); a.w(fsub_s(20, 20, 21))
        a.w(fmul_s(18, 18, 18)); a.w(fmadd_s(18, 19, 19, 18)); a.w(fmadd_s(18, 20, 20, 18))   # s18 = dist^2
        a.w(scvtf_s_w(19, 11)); a.ldr_s_lit(20, 'c_dk'); a.ldr_s_lit(21, 'c_d0')
        a.w(fmadd_s(19, 19, 20, 21))                                                      # D = D0 + (pct-25)*K
        a.w(fadd_s(19, 19, 16)); a.w(fmul_s(19, 19, 19))                                  # (D + r)^2
        a.w(fcmp_s(18, 19)); a.bcond(13, 'ho_orig')                                       # dist^2 <= (D+r)^2 (or NaN): draw
        a.w(RET)                                                                          # too far and small: skip (void fn, nothing pushed yet)
        a.label('ho_orig')
        a.w(OBJ_FIRST); a.b(OBJ_FN + 4)

    # ======================= hook: phrase lookup =======================
    a.label('h_phrase')
    a.w(0x51151C09)                                      # sub w9,w0,#0x547   (displaced original instruction)
    a.w(0x51000000 | ((0x2000 >> 12) << 10) | (1 << 22) | (0 << 5) | 10)   # sub w10,w0,#2,lsl#12   (w0-0x2000)
    a.w(cmp_w_i(10, 0x40)); a.bcond(2, 'ph_orig')       # b.hs
    a.adr(0, 'strtab'); a.w(add_x_lsl(0, 0, 10, 4)); a.w(RET)
    a.label('ph_orig'); a.b(LOOKUP + 4)

    # ---- data (16-aligned) ----
    while (a.pc & 15): a.w(0)
    a.label('fname')
    fn = b'P3Patch.ini\0'; fn += b'\0' * (-len(fn) % 4)
    for i in range(0, len(fn), 4): a.w(struct.unpack_from('<I', fn, i)[0])
    while (a.pc & 15): a.w(0)
    a.label('tab_grain')
    for v in GRAIN_S: a.w(f32bits(v))
    while (a.pc & 15): a.w(0)
    a.label('tab_sharp')
    for v in SHARP_S: a.w(f32bits(v))
    while (a.pc & 15): a.w(0)
    a.label('opt_shadow')
    for v in (0x9ee, 0x9e4, 0xf41, 0xf42, 0x820): a.w(v)
    a.w(0xFFFFFFFF)
    while (a.pc & 15): a.w(0)
    a.label('opt_grain')
    for k in range(len(GRAIN)): a.w(ID_OPT + k)
    a.w(0xFFFFFFFF)
    while (a.pc & 15): a.w(0)
    a.label('c_50000'); a.w(f32bits(50000.0))
    a.label('c_001'); a.w(f32bits(0.01))
    a.label('c_floor'); a.w(f32bits(10000.0))
    a.label('c_rmax'); a.w(f32bits(OBJ_R_MAX))
    a.label('c_d0'); a.w(f32bits(OBJ_D0))
    a.label('c_dk'); a.w(f32bits((OBJ_D100 - OBJ_D0) / (RD_MAX - 1 - RD_MIN)))
    while (a.pc & 15): a.w(0)
    a.label('strtab')
    ent = [b''] * 0x40
    ent[0] = b'120'
    ent[ID_ROW - 0x2000] = ROW_NAME.encode()
    for k, s in enumerate(GRAIN): ent[ID_OPT - 0x2000 + k] = s.encode()
    ent[ID_ROW2 - 0x2000] = ROW2_NAME.encode()
    ent[ID_ROW3 - 0x2000] = ROW3_NAME.encode()
    if HAS_LICM: ent[ID_ROW4 - 0x2000] = ROW4_NAME.encode()
    blob = b''
    for s in ent:
        assert len(s) <= 15, s
        blob += s + b'\0' * (16 - len(s))
    for i in range(0, len(blob), 4): a.w(struct.unpack_from('<I', blob, i)[0])
    words = a.finish()
    assert a.pc - CAVE <= CAVE_MAX, 'cave overflow %x' % a.pc
    return words, a.labels


def b_(src, dst):
    off = (dst - src) // 4
    assert -(1 << 25) <= off < (1 << 25)
    return 0x14000000 | (off & 0x3FFFFFF)


def bl_(src, dst):
    return 0x94000000 | (b_(src, dst) & 0x3FFFFFF)


def w(d, a): return struct.unpack_from('<I', d, a)[0]
def put(d, a, v): struct.pack_into('<I', d, a, v & 0xFFFFFFFF)


# Per-version sites: 3.0.3 (versionCode 20) is what the constants above hold; 3.0.4 (versionCode 22) below.
CFG304 = dict(
    CAVE=0x5380000, BSS_OLD_END=0x537de58, MEMSZ_OLD=0x4da8858,
    OLD_TABLE=0x5c5fe8, OLD_TERM=0x5c6120, OLD_TABLE2=0x5c69d8, OLD_TERM2=0x5c6b10,
    NODE_PTR_VADDR=0x5c6278, NODE_PTR2_VADDR=0x5c6c68, BACKLINK=0x5c6240,
    LOOKUP=0x2ffd64, SAVE_FN=0x37f958,
    SHADER_CALLS=(0x16663c, 0x1670f4), PLT_CREATE_SHADER=0x5b5ee0,
    F_OPEN=0x115668, F_READ=0x115990, F_WRITE=0x11835c, F_CLOSE=0x1159b8,
    CTOR0_SLOT=0x5cc4c0,
    FPS_LOAD_CALL=0x37fda4, FPS_FN=0x181370, FPS_IDX=0x42740a0, FPS_GET=0x181314,
    PROJ_FN=0x17cd30, OBJ_FN=0x153bfc, CAM=0x4280078, JIT_SITE=0x3a6f58,
    SHADOW=dict(VAR=0x427409c, ROW_P1=0xb0, LOAD=0x37fd7c, LOAD_WORD=0xB901DEA8, CLAMP=0x181794, CLAMP_W0=0x7100051F, CLAMP_W1=0x1A9FB508, ADD=0x1553ac, ADD_WORD=0xD101C3FF),
    LICM=dict(PLT_MALLOC=0x5b5740, PLT_MEMCPY=0x5b5620, LOADER=0x166394, LOADER_WORD0=0xA9BA7BFD,
              SITES=((0x1665c0, 0x5b5740), (0x1665ec, 0x5b5740), (0x1665fc, 0x5b5620))),   # shader loader: malloc(size+1), memcpy(dst, src, size)
)
CFG303 = dict(
    CAVE=CAVE, BSS_OLD_END=BSS_OLD_END, MEMSZ_OLD=0x4da8a58,
    OLD_TABLE=OLD_TABLE, OLD_TERM=OLD_TERM, OLD_TABLE2=OLD_TABLE2, OLD_TERM2=OLD_TERM2,
    NODE_PTR_VADDR=0x5c3090, NODE_PTR2_VADDR=0x5c3a80, BACKLINK=0x5c3058,
    LOOKUP=LOOKUP, SAVE_FN=SAVE_FN,
    SHADER_CALLS=SHADER_CALLS, PLT_CREATE_SHADER=PLT_CREATE_SHADER,
    F_OPEN=F_OPEN, F_READ=F_READ, F_WRITE=F_WRITE, F_CLOSE=F_CLOSE,
    CTOR0_SLOT=0x5c92d0,
    FPS_LOAD_CALL=FPS_LOAD_CALL, FPS_FN=FPS_FN, FPS_IDX=FPS_IDX, FPS_GET=FPS_GET,
    PROJ_FN=0x17c798, OBJ_FN=None, CAM=None, LICM=None, JIT_SITE=None, SHADOW=None,
)

# v3.0.6 (versionCode 25). NOTE: the dict above named CFG304 holds the v3.0.5 sites (it is what the 3.0.5 build uses). Every 3.0.6 value below is the 3.0.5 value mapped with
# tools/port/vamap.py (code / .data.rel.ro) or read from the game's own data: the .bss row-value pointers of the Graphics page table are all +0xe00 (read from the table rows
# themselves), BSS_OLD_END comes from the .bss program header (0x5d6400 + 0x4da8858). The guards in use_version() / patch_so() must pass on the real 3.0.6 lib.
CFG306 = dict(
    CAVE=0x5380000, BSS_OLD_END=0x537ec58, MEMSZ_OLD=0x4da8858,
    OLD_TABLE=0x5c6e98, OLD_TERM=0x5c6fd0, OLD_TABLE2=0x5c7888, OLD_TERM2=0x5c79c0,
    NODE_PTR_VADDR=0x5c7128, NODE_PTR2_VADDR=0x5c7b18, BACKLINK=0x5c70f0,
    LOOKUP=0x2fff9c, SAVE_FN=0x37fbe4,
    SHADER_CALLS=(0x166700, 0x1671b8), PLT_CREATE_SHADER=0x5b6d90,
    F_OPEN=0x1156e4, F_READ=0x115a0c, F_WRITE=0x1183d8, F_CLOSE=0x115a34,
    CTOR0_SLOT=0x5cd370,
    FPS_LOAD_CALL=0x380030, FPS_FN=0x181434, FPS_IDX=0x4274ea0, FPS_GET=0x1813d8,
    PROJ_FN=0x17cdf4, OBJ_FN=0x153cc0, CAM=0x4280e78, JIT_SITE=0x3a71f4,
    SHADOW=dict(VAR=0x4274e9c, ROW_P1=0xb0, LOAD=0x380008, LOAD_WORD=0xB901DEA8, CLAMP=0x181858, CLAMP_W0=0x7100051F, CLAMP_W1=0x1A9FB508, ADD=0x155470, ADD_WORD=0xD101C3FF),
    LICM=dict(PLT_MALLOC=0x5b65f0, PLT_MEMCPY=0x5b64d0, LOADER=0x166458, LOADER_WORD0=0xA9BA7BFD,
              SITES=((0x166684, 0x5b65f0), (0x1666b0, 0x5b65f0), (0x1666c0, 0x5b64d0))),
)


def use_version(d):
    for cfg in (CFG303, CFG304, CFG306):
        if struct.unpack_from('<Q', d, cfg['NODE_PTR_VADDR'] + DATA_DELTA)[0] == cfg['OLD_TABLE'] and \
           struct.unpack_from('<Q', d, cfg['NODE_PTR2_VADDR'] + DATA_DELTA)[0] == cfg['OLD_TABLE2'] and \
           w(d, cfg['SAVE_FN']) == 0xA9BC7BFD:
            g = globals()
            g.update(cfg)
            g['HAS_LICM'] = bool(cfg['LICM']) and os.environ.get('P3_LICM', '1') != '0'
            g['HAS_JIT'] = bool(cfg['JIT_SITE']) and os.environ.get('P3_JITTER_LINK', '1') != '0' and os.environ.get('P3_NO_JITTER', '0') != '1' \
                and w(d, cfg['JIT_SITE']) == JIT_ORIG and w(d, cfg['JIT_SITE'] - 4) == JIT_PREV
            if g['HAS_LICM']:
                g.update(cfg['LICM'])
                g['NROWS'] = 18 + 1
                g['FPS_OFF'] = 0x10 + 2 * g['NROWS'] * 24
                g['VAL_LICM'] = g['FPS_OFF'] + 4              # after the saved FPS word, below the radio words at +0x400
                g['VAL_SHON'] = g['FPS_OFF'] + 0x14           # SHADOWS Off latched at start-up (0 / 1); +8..+0x10 are the fog skip words
                assert g['VAL_SHON'] + 4 <= 0x400
                g.update(cfg['SHADOW'])
            g['BSS'] = cfg['BSS_OLD_END']
            g['BSS_TABLE'] = g['BSS'] + 0x10
            g['BSS_TABLE2'] = g['BSS_TABLE'] + g['NROWS'] * 24
            g['NODE_PTR_FILEOFF'] = cfg['NODE_PTR_VADDR'] + DATA_DELTA
            g['NODE_PTR2_FILEOFF'] = cfg['NODE_PTR2_VADDR'] + DATA_DELTA
            g['CTOR0_FILEOFF'] = cfg['CTOR0_SLOT'] + DATA_DELTA
            g['CTOR0_ORIG'] = struct.unpack_from('<Q', d, g['CTOR0_FILEOFF'])[0]
            assert g['BSS'] % 8 == 0 and (g['BSS'] & 0xFFF) + 0x10 + 2 * g['NROWS'] * 24 + 0x300 <= 0x2000
            assert g['CAVE'] > g['BSS'] + 0x1000 and g['CAVE'] % SEG_ALIGN == 0
            return
    raise AssertionError('unsupported libpayback3.so (not v3.0.3 / v3.0.4 / v3.0.5 / v3.0.6)')


PARTS = int(os.environ.get('P3_MENU_PARTS', 'df'), 16)   # 80 FPS BOOST swap code (v3.0.4), 40 object draw distance (v3.0.4), 1 row+table, 2 phrase hook, 4 shader hook (S sentinel), 10 save/load, 20 far-plane scaling (projection hook; OFF by default: it blacked out the sky, the lower the slider the bigger the black area; set P3_MENU_PARTS=7f to test it)


def patch_so(data):
    d = bytearray(data)
    use_version(d)
    assert w(d, SAVE_FN) == 0xA9BC7BFD, 'save fn prologue changed'          # stp x29,x30,[sp,#-0x40]!
    for c in SHADER_CALLS:
        assert w(d, c) == bl_(c, PLT_CREATE_SHADER), 'shader call changed at %x' % c
    assert struct.unpack_from('<Q', d, NODE_PTR_FILEOFF)[0] == OLD_TABLE, 'page node pointer changed'
    assert struct.unpack_from('<Q', d, NODE_PTR2_FILEOFF)[0] == OLD_TABLE2, 'in-game page node pointer changed'
    assert w(d, OLD_TERM2 + DATA_DELTA) == 34 and w(d, OLD_TABLE2 + 24 + DATA_DELTA) == 35 and w(d, OLD_TERM2 + 24 + DATA_DELTA) == 1, 'in-game table changed'
    assert w(d, FPS_LOAD_CALL) == bl_(FPS_LOAD_CALL, FPS_FN), 'fps load call changed'
    assert w(d, OLD_TERM + DATA_DELTA) == 34 and w(d, OLD_TABLE + 24 + DATA_DELTA) == 35
    assert w(d, OLD_TERM + 24 + DATA_DELTA) == 1 and struct.unpack_from('<Q', d, OLD_TERM + 32 + DATA_DELTA)[0] == BACKLINK, 'back-link row changed'
    assert VAL_JIT >= (VAL_LICM + 4 if HAS_LICM else 0x380), 'jitter latch overlaps the row values'
    assert w(d, PROJ_FN) == PROJ_FIRST and d[PROJ_FN + 4:PROJ_FN + 4 + len(PROJ_SIG)] == PROJ_SIG, 'projection fn changed'
    if OBJ_FN:
        assert tuple(w(d, OBJ_FN + 4 * i) for i in range(3)) == OBJ_SIGWORDS, 'object batch fn changed'
    if HAS_LICM:
        assert w(d, LOADER) == LOADER_WORD0, 'shader loader prologue changed'
        for site, plt in SITES: assert w(d, site) == bl_(site, plt), 'shader loader malloc / memcpy call changed at %x' % site
    nt = struct.unpack_from('<IIQQQQQQ', d, PHDR_NOTE)
    assert nt[0] == 4 and nt[2] == 0x238 and nt[5] == 0xbc, 'phdr #8 is not the PT_NOTE we expect'
    words, L = build()
    code = struct.pack('<%dI' % len(words), *words)
    assert len(code) <= CAVE_MAX
    off = (len(d) + SEG_ALIGN - 1) & ~(SEG_ALIGN - 1)
    assert off % SEG_ALIGN == CAVE % SEG_ALIGN == 0
    d += b'\0' * (off - len(d)) + code
    struct.pack_into('<IIQQQQQQ', d, PHDR_NOTE, 1, 5, off, CAVE, CAVE, len(code), len(code), SEG_ALIGN)   # PT_LOAD, R+X
    if PARTS & 0x10:
        put(d, SAVE_FN, b_(SAVE_FN, L['h_save']))
        put(d, FPS_LOAD_CALL, bl_(FPS_LOAD_CALL, L['h_fps']))
    if HAS_LICM and PARTS & 0x10:
        assert w(d, LOAD) == LOAD_WORD and w(d, CLAMP) == CLAMP_W0 and w(d, CLAMP + 4) == CLAMP_W1 and w(d, ADD) == ADD_WORD, 'shadows sites changed'
        assert struct.unpack_from('<Q', d, OLD_TABLE + DATA_DELTA + 0xa8 + 8)[0] == struct.unpack_from('<Q', d, OLD_TABLE2 + DATA_DELTA + 0xa8 + 8)[0]
        put(d, LOAD, b_(LOAD, L['h_shload'])); put(d, CLAMP, b_(CLAMP, L['h_shclamp'])); put(d, ADD, b_(ADD, L['h_shskip']))
    if PARTS & 0x04:
        for c in SHADER_CALLS: put(d, c, bl_(c, L['h_shader']))
    if PARTS & 0x02:
        put(d, LOOKUP, b_(LOOKUP, L['h_phrase']))
    if PARTS & 0x20:
        put(d, PROJ_FN, b_(PROJ_FN, L['h_proj']))
    if HAS_JIT:
        put(d, JIT_SITE, b_(JIT_SITE, L['h_jit']))
    if PARTS & 0x40 and OBJ_FN:
        put(d, OBJ_FN, b_(OBJ_FN, L['h_obj']))
    if PARTS & 0x01:
        assert struct.unpack_from('<Q', d, CTOR0_FILEOFF)[0] == CTOR0_ORIG, 'init_array[0] changed'
        struct.pack_into('<Q', d, CTOR0_FILEOFF, L['h_ctor'])
        struct.pack_into('<Q', d, NODE_PTR_FILEOFF, BSS_TABLE)
        struct.pack_into('<Q', d, NODE_PTR2_FILEOFF, BSS_TABLE2)
    memsz = struct.unpack_from('<Q', d, PHDR_LOAD3_MEMSZ)[0]
    assert memsz == MEMSZ_OLD, 'unexpected .bss size'
    struct.pack_into('<Q', d, PHDR_LOAD3_MEMSZ, memsz + MEMSZ_ADD)
    return bytes(d)


def patch_apk(apk):
    out = apk + '.new'
    with zipfile.ZipFile(apk) as zi, zipfile.ZipFile(out, 'w') as zo:
        for info in zi.infolist():
            data = zi.read(info.filename)
            if info.filename == LIB:
                data = patch_so(data)
                print('patched', LIB, 'Graphics rows: REMOVE GRAIN, RENDER DISTANCE, SHARP IMAGE' + (', FPS BOOST' if HAS_LICM else ''))
            zo.writestr(info, data, compress_type=info.compress_type)
    os.replace(out, apk)


if __name__ == '__main__':
    if os.environ.get('P3_RUNTIME', '1') == '0':
        print('runtime graphics rows disabled'); sys.exit(0)
    patch_apk(sys.argv[1])

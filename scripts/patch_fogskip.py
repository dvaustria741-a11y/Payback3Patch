#!/usr/bin/env python3
"""FPS BOOST, part 3 (v3.0.4 only): run the fog volume passes (FogScatter + FogIntegrate) on every other frame.

Uses the same Options > Graphics > FPS BOOST On/Off value as patch_licm.py (read from the data page of the menu cave, latched on first use, so
a change in the menu applies after a restart like the shader part). Off = the game code runs exactly as before.

What the game does (libpayback3.so v3.0.4, read from the code):
  * fog function 0x3c5700 (called once per frame from 0x3c5a58): handles two one-off events first (flag 0x4491239 -> pipeline 0x60 clear,
    flag 0x4491252 -> history/reset passes), then at 0x3c5788 runs FogScatter (pipeline 0x5e, 24x12x16 groups) when [0x4280148]==0,
    then FogIntegrate (pipeline 0x5f), then flips the ping-pong index [0x44913d4] (1 - x). Barrier calls there are the 0x170260 stub (a bare ret).
  * the ping-pong index is the only state the passes change, and it is changed after the dispatches.
What this patch does:
  * site D (0x3c5788, the instruction that loads [0x4280148]): on every 2nd frame jumps to the function epilogue (0x3c57f4), skipping
    bind + dispatch + flip of both passes. Nothing else is touched, so the volume and the ping-pong index stay exactly as the last run left them
    (the volume read by the rest of the frame is the previous result).
  * site E (0x3c5864, the instruction that clears flag 0x4491239 after the pipeline 0x60 pass): also sets a "force run" word, so the frame
    right after a fog (re)initialisation is never skipped. Frames that take the 0x4491252 event path never reach site D, so they always run.
Verified at build time: original instruction words at both sites and at the three jump targets; menu cave present and LICM code present.
Env: P3_LICM=0 disables (same switch as the shader part).
"""
import os, struct, sys, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import patch_menu as M
from p3ver import V306

LIB = M.LIB
CAVE, SEG_ALIGN, CAVE_END_MAX = 0x5380000, 0x4000, 0x9000 + 0x400000
PHDR_NOTE, PHDR_LOAD3 = M.PHDR_NOTE, 0x40 + 3 * 0x38
NROWS = 19
VAL_LICM = 0x10 + 2 * NROWS * 24 + 4   # FPS BOOST row value (0 / 1), same word patch_licm / the row use
LATCH, FORCE, TOGF = 0x3a8, 0x3ac, 0x3b0     # new words in the zero page: latched value (0 = unset, 1 = Off, 2 = On), force-run, toggle
if not V306:    # v3.0.5 (versionCode 24); the table the script was made for
    BSS = 0x537de58                      # == CFG304['BSS_OLD_END']
    CFG = M.CFG304
    SITE_D, ORIG_D = 0x3c5788, 0xB9414AA8    # ldr w8,[x21,#0x148]
    SITE_E, ORIG_E = 0x3c5864, 0x3908E6DF    # strb wzr,[x22,#0x239]
    BACK_D, ORIG_BACK_D = 0x3c578c, 0x90020675   # adrp x21,#0x4491000
    BACK_E, ORIG_BACK_E = 0x3c5868, 0x90020668   # adrp x8,#0x4491000
    EPILOGUE, ORIG_EPI = 0x3c57f4, 0xF9401688    # ldr x8,[x20,#0x28]  (stack-protector check, then restores and returns)
else:           # v3.0.6 (versionCode 25): same function, same instructions; only the immediates / adrp pages moved (.bss +0xe00, code +0x2a4..+0x2bc here).
    # Read from the 3.0.6 lib (llvm-objdump + tools/port/vamap.py): D ldr w8,[x21,#0xf48] (= 0x4280f48, the mapped 0x4280148), E strb wzr,[x22,#0x39] (x22 = page 0x4492000, the mapped 0x4491239),
    # the two adrp words now point to page 0x4492000, the epilogue word is unchanged.
    BSS = 0x537ec58                      # == CFG306['BSS_OLD_END']
    CFG = M.CFG306
    SITE_D, ORIG_D = 0x3c5a24, 0xB94F4AA8
    SITE_E, ORIG_E = 0x3c5b00, 0x3900E6DF
    BACK_D, ORIG_BACK_D = 0x3c5a28, 0xB0020675
    BACK_E, ORIG_BACK_E = 0x3c5b04, 0xB0020668
    EPILOGUE, ORIG_EPI = 0x3c5a90, 0xF9401688
EQ, NE = 0, 1


def b_to(pc, t): return 0x14000000 | (((t - pc) // 4) & 0x3FFFFFF)


def build(base):
    a = M.Asm(base)
    a.label('D')
    a.addr(17, BSS)
    a.w(M.ldr_w(16, 17, LATCH)); a.cbnz_w(16, 'have')
    a.w(M.ldr_w(16, 17, VAL_LICM)); a.w(M.add_w_i(16, 16, 1)); a.w(M.str_w(16, 17, LATCH))
    a.label('have')
    a.w(M.cmp_w_i(16, 2)); a.bcond(NE, 'run')              # latched Off (or an invalid value): stock behaviour
    a.w(M.ldr_w(16, 17, FORCE)); a.cbz_w(16, 'noforce')
    a.w(M.str_w(31, 17, FORCE))                            # fog was just re-initialised: run this frame, skip the next
    a.w(M.movz_w(16, 1)); a.w(M.str_w(16, 17, TOGF)); a.b('run')
    a.label('noforce')
    a.w(M.ldr_w(16, 17, TOGF)); a.cbz_w(16, 'doit')
    a.w(M.str_w(31, 17, TOGF))                             # skip this frame, run the next
    a.b(EPILOGUE)
    a.label('doit')
    a.w(M.movz_w(16, 1)); a.w(M.str_w(16, 17, TOGF))
    a.label('run')
    a.w(ORIG_D); a.b(BACK_D)
    a.label('E')
    a.addr(17, BSS)
    a.w(M.movz_w(16, 1)); a.w(M.str_w(16, 17, FORCE))
    a.w(ORIG_E); a.b(BACK_E)
    return a


def patch_so(lib):
    d = bytearray(lib)
    nt = struct.unpack_from('<IIQQQQQQ', d, PHDR_NOTE)
    if not (nt[0] == 1 and nt[1] == 5 and nt[3] == CAVE):
        print('patch_fogskip: no patch_menu cave, skipped'); return None
    off, filesz = nt[2], nt[5]
    assert nt[6] == filesz and off + filesz == len(d), 'menu cave is not the last thing in the lib file'
    slot, magic = struct.unpack_from('<QI', d, off)
    if magic != M.LICM_MAGIC:
        print('patch_fogskip: the menu cave has no FPS BOOST code (not v3.0.4 or P3_LICM=0), skipped'); return None
    assert slot != 0, 'run patch_licm.py first'
    C = CFG
    assert BSS == C['BSS_OLD_END']
    l3 = struct.unpack_from('<IIQQQQQQ', d, PHDR_LOAD3)
    assert l3[3] + l3[6] == BSS + M.MEMSZ_ADD, 'unexpected .bss end'
    assert TOGF + 4 <= M.MEMSZ_ADD and max(LATCH, FORCE, TOGF) < 0x400, 'new words overlap the radio words'
    cave = bytes(d[off:off + filesz])
    assert struct.pack('<I', M.ldr_w(9, 8, VAL_LICM)) in cave, 'FPS BOOST value offset 0x%x not used by the cave code' % VAL_LICM
    for site, orig in ((SITE_D, ORIG_D), (SITE_E, ORIG_E), (BACK_D, ORIG_BACK_D), (BACK_E, ORIG_BACK_E), (EPILOGUE, ORIG_EPI)):
        assert M.w(d, site) == orig, 'unexpected instruction at 0x%x (not the supported lib?)' % site
    pad = -filesz % 16
    base = CAVE + filesz + pad
    a = build(base)
    code = struct.pack('<%dI' % len(a.items), *a.finish())
    assert filesz + pad + len(code) <= CAVE_END_MAX, 'cave too large'
    d += b'\0' * pad + code
    for site, lab in ((SITE_D, 'D'), (SITE_E, 'E')):
        struct.pack_into('<I', d, site, b_to(site, a.labels[lab]))
    n = filesz + pad + len(code)
    struct.pack_into('<QQ', d, PHDR_NOTE + 32, n, n)
    return bytes(d)


def main(split_apk):
    with zipfile.ZipFile(split_apk) as z: lib = z.read(LIB)
    new = patch_so(lib)
    if new is None: return
    out = split_apk + '.new'
    with zipfile.ZipFile(split_apk) as zi, zipfile.ZipFile(out, 'w') as zo:
        for info in zi.infolist():
            zo.writestr(info, new if info.filename == LIB else zi.read(info.filename), compress_type=info.compress_type)
    os.replace(out, split_apk)
    print('patch_fogskip: fog volume passes run every 2nd frame when FPS BOOST is On (sites 0x%x, 0x%x)' % (SITE_D, SITE_E))


if __name__ == '__main__':
    if os.environ.get('P3_LICM', '1') == '0':
        print('FPS BOOST disabled'); sys.exit(0)
    main(sys.argv[1])

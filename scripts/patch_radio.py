#!/usr/bin/env python3
"""Patch libpayback3.so (arm64) inside split_config.arm64_v8a.apk: radio song picker core (step 1, no UI yet).

Adds a way to play a chosen song on the radio station the player is currently tuned to.
  * Hook: entry of the music manager update (runs every frame). It counts frames and, once a second, reads P3Radio.txt
    (same folder as P3Patch.ini) with the game's own file API. The file holds 4 ASCII digits = song number, 1-based,
    in the order of Data/Music/_Playlist.txt (1..56). 0000 or a bad value does nothing. A number is applied once; change
    it (or write another number and back) to play a song again.
  * Apply: only while a radio station is the active music state (states 4..8). It writes the song index as that
    station's current track, zeroes that station's elapsed time, then asks the game to stop the current stream
    (same call the game itself uses); the update function then starts the new track from the station tables.
    Not tuned to a station: nothing happens and the file is polled again next second.
  * The play routine (apply_pick, w0 = song index, returns w0 = 1 applied / 0 not applied) is kept as a separate
    function so the radio panel can call it later.
Runs after patch_menu.py: its code is appended to the menu cave segment (phdr #8, already a PT_LOAD at CAVE) and its two
state words live in the zero page that patch_menu.py added after .bss. Sites verified for v3.0.4 (versionCode 22) only;
any other lib is left untouched. Env: P3_RADIO (default 1, 0 = off).
"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__))); from p3ver import A, F  # v3.0.6: A() maps 3.0.5 addresses, F() picks the _306 blob
import os, struct, sys, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import patch_menu as M
from patch_menu import (Asm, u32, movz_w, add_x_i, add_w_i, add_x_lsl, cmp_w_i, ldr_w, str_w, stp_pre, ldp_post,
                        stp_off, ldp_off, mov_x, RET, MOV_FP, b_, bl_, w, put)

LIB = M.LIB
PHDR_NOTE = M.PHDR_NOTE
PHDR_LOAD3 = 0x40 + 3 * 0x38

# ---- v3.0.4 sites (read from the base lib dex-free: update fn, music state tables) ----------------------------------
CFG = dict(
    CAVE=0x5380000, BSS_OLD_END=A(0x537de58),
    UPDATE=A(0x1c532c), UPDATE_WORD0=0xD10643FF,        # sub sp, sp, #0x190 (first instruction of the music manager update)
    STATE=A(0x2d72a4c),                                  # active music state; 4..8 = radio station 0..4
    NCOUNT=A(0x2d72a48),                                 # number of songs in the names table
    TRACK=A(0x2d72a68),                                  # u32[state] current track index of each state
    POS=A(0x2d72ab0),                                    # u32[state] elapsed ticks / resume position of each state
    STREAM=A(0x2d72718),                                 # current stream slot (pointer)
    STOP=A(0x1bc7b4),                                    # stop stream: x0 = &slot (clears the slot)
    F_OPEN=A(0x115668), F_READ=A(0x115990), F_CLOSE=A(0x1159b8),
)
RBSS_OFF = 0x400            # radio words at BSS_OLD_END + 0x400: [0] frame counter, [4] last applied song number
POLL_MASK = 0x3F            # poll every 64th update call


def sub_w_i(rd, rn, imm): assert 0 <= imm < 4096; return 0x51000000 | (imm << 10) | (rn << 5) | rd
def add_w_lsl(rd, rn, rm, sh): return 0x0B000000 | (rm << 16) | (sh << 10) | (rn << 5) | rd
def and_w_mask(rd, rn, bits): assert 0 < bits < 32; return 0x12000000 | ((bits - 1) << 10) | (rn << 5) | rd   # and wd, wn, #(2^bits-1)
def mov_w(rd, rm): return 0x2A0003E0 | (rm << 16) | rd
def movn_w(rd, imm): return 0x12800000 | (imm << 5) | rd
def ldrb_w(rt, rn, off): assert 0 <= off < 4096; return 0x39400000 | (off << 10) | (rn << 5) | rt
def str_d(rt, rn, off): assert off % 8 == 0; return 0xFD000000 | ((off // 8) << 10) | (rn << 5) | rt
def ldr_d(rt, rn, off): assert off % 8 == 0; return 0xFD400000 | ((off // 8) << 10) | (rn << 5) | rt


def build(cave_base, c):
    a = Asm(cave_base)
    rb = c['BSS_OLD_END'] + RBSS_OFF
    # ======================= apply_pick(w0 = song index) -> w0 = 1 applied / 0 not =======================
    a.label('apply_pick')
    a.w(stp_pre(29, 30, 31, -0x20)); a.w(MOV_FP); a.w(stp_off(19, 20, 31, 0x10))
    a.w(mov_w(19, 0))
    a.addr(8, c['NCOUNT']); a.w(ldr_w(9, 8, 0)); a.w(0x6B00001F | (9 << 16) | (19 << 5)); a.bcond(2, 'ap_fail')   # cmp w19,w9 ; b.hs
    a.addr(8, c['STATE']); a.w(ldr_w(20, 8, 0))
    a.w(sub_w_i(9, 20, 4)); a.w(cmp_w_i(9, 5)); a.bcond(2, 'ap_fail')                                        # state-4 >= 5 -> not a radio station
    a.addr(8, c['TRACK']); a.w(add_x_lsl(8, 8, 20, 2)); a.w(str_w(19, 8, 0))                                  # TRACK[state] = song
    a.addr(8, c['POS']); a.w(add_x_lsl(8, 8, 20, 2)); a.w(str_w(31, 8, 0))                                    # POS[state] = 0 (str wzr)
    a.addr(0, c['STREAM']); a.bl(c['STOP'])
    a.w(movz_w(0, 1)); a.b('ap_ret')
    a.label('ap_fail'); a.w(movz_w(0, 0))
    a.label('ap_ret'); a.w(ldp_off(19, 20, 31, 0x10)); a.w(ldp_post(29, 30, 31, 0x20)); a.w(RET)

    # ======================= radio_poll: called every update =======================
    a.label('radio_poll')
    a.w(stp_pre(29, 30, 31, -0x50)); a.w(MOV_FP); a.w(stp_off(19, 20, 31, 0x10)); a.w(stp_off(21, 22, 31, 0x20))
    a.addr(19, rb)
    a.w(ldr_w(8, 19, 0)); a.w(add_w_i(8, 8, 1)); a.w(str_w(8, 19, 0))
    a.w(and_w_mask(9, 8, 6)); a.cbnz_w(9, 'rp_done')                                                         # only every 64th call
    a.adr(0, 'rfile'); a.w(movz_w(1, 2)); a.bl(c['F_OPEN']); a.cbz(0, 'rp_done')
    a.w(mov_x(20, 0)); a.w(movn_w(22, 0))                                                                    # w22 = -1 (invalid)
    a.w(add_x_i(1, 31, 0x30)); a.w(movz_w(2, 4)); a.bl(c['F_READ'])
    a.w(cmp_w_i(0, 1)); a.bcond(1, 'rp_close')                                                               # need all 4 bytes
    a.w(movz_w(21, 0))
    for k in range(4):
        a.w(ldrb_w(8, 31, 0x30 + k)); a.w(sub_w_i(8, 8, 0x30)); a.w(cmp_w_i(8, 10)); a.bcond(2, 'rp_close')   # b.hs: not a digit
        a.w(add_w_lsl(21, 21, 21, 2)); a.w(add_w_lsl(21, 8, 21, 1))                                          # w21 = w21*10 + digit
    a.w(mov_w(22, 21))
    a.label('rp_close'); a.w(mov_x(0, 20)); a.bl(c['F_CLOSE'])
    a.w(cmp_w_i(22, 1)); a.bcond(11, 'rp_done')                                                              # b.lt: <1 or invalid
    a.w(ldr_w(8, 19, 4)); a.w(0x6B00001F | (8 << 16) | (22 << 5)); a.bcond(0, 'rp_done')                    # cmp w22,w8 ; b.eq: already applied
    a.w(sub_w_i(0, 22, 1)); a.bl('apply_pick')
    a.cbz_w(0, 'rp_done')
    a.w(str_w(22, 19, 4))
    a.label('rp_done'); a.w(ldp_off(19, 20, 31, 0x10)); a.w(ldp_off(21, 22, 31, 0x20)); a.w(ldp_post(29, 30, 31, 0x50)); a.w(RET)

    # ======================= hook: music manager update entry =======================
    a.label('h_update')
    a.w(stp_pre(29, 30, 31, -0xA0)); a.w(MOV_FP)
    a.w(stp_off(0, 1, 31, 0x10)); a.w(stp_off(2, 3, 31, 0x20)); a.w(stp_off(4, 5, 31, 0x30)); a.w(stp_off(6, 7, 31, 0x40))
    a.w(str_d(0, 31, 0x50))
    a.bl('radio_poll')
    a.w(ldp_off(0, 1, 31, 0x10)); a.w(ldp_off(2, 3, 31, 0x20)); a.w(ldp_off(4, 5, 31, 0x30)); a.w(ldp_off(6, 7, 31, 0x40))
    a.w(ldr_d(0, 31, 0x50))
    a.w(ldp_post(29, 30, 31, 0xA0))
    a.w(c['UPDATE_WORD0'])                                                                                   # displaced first instruction
    a.b(c['UPDATE'] + 4)

    while (a.pc & 15): a.w(0)
    a.label('rfile')
    fn = b'P3Radio.txt\0'; fn += b'\0' * (-len(fn) % 4)
    for i in range(0, len(fn), 4): a.w(struct.unpack_from('<I', fn, i)[0])
    while (a.pc & 15): a.w(0)
    return a.finish(), a.labels


def patch_so(data):
    d = bytearray(data)
    c = CFG
    if not (len(d) > c['UPDATE'] + 4 and w(d, c['UPDATE']) == c['UPDATE_WORD0'] and w(d, A(0x1c4e14)) == 0xA9BE7BFD
            and w(d, c['STOP']) == 0xA9BE7BFD and w(d, c['F_CLOSE']) == 0x14000000 | ((A(0x5b5800) - c['F_CLOSE']) // 4 & 0x3FFFFFF)):
        print('patch_radio: lib is not v3.0.4, skipped'); return bytes(d)
    nt = struct.unpack_from('<IIQQQQQQ', d, PHDR_NOTE)
    if nt[0] == 4:
        print('patch_radio: patch_menu cave not present (P3_RUNTIME=0), skipped'); return bytes(d)
    assert nt[0] == 1 and nt[1] == 5 and nt[3] == c['CAVE'], 'phdr #8 is not the patch_menu cave'
    off, filesz = nt[2], nt[5]
    assert nt[6] == filesz and off + filesz == len(d), 'menu cave is not the last thing in the lib file'
    l3 = struct.unpack_from('<IIQQQQQQ', d, PHDR_LOAD3)
    assert l3[3] + l3[6] == c['BSS_OLD_END'] + M.MEMSZ_ADD, 'unexpected .bss end (patch_menu not applied?)'
    assert RBSS_OFF + 16 <= M.MEMSZ_ADD, 'radio words outside the zero page added by patch_menu'
    base = c['CAVE'] + filesz
    assert base % 16 == 0
    words, L = build(base, c)
    code = struct.pack('<%dI' % len(words), *words)
    assert filesz + len(code) <= 0x3000 + 0x2000, 'cave too large'
    d += code
    struct.pack_into('<QQ', d, PHDR_NOTE + 32, filesz + len(code), filesz + len(code))                       # p_filesz, p_memsz
    put(d, c['UPDATE'], b_(c['UPDATE'], L['h_update']))
    return bytes(d)


def patch_apk(apk):
    out = apk + '.new'
    with zipfile.ZipFile(apk) as zi, zipfile.ZipFile(out, 'w') as zo:
        for info in zi.infolist():
            data = zi.read(info.filename)
            if info.filename == LIB:
                new = patch_so(data)
                if new != data: print('patched', LIB, 'radio song picker core (P3Radio.txt)')
                data = new
            zo.writestr(info, data, compress_type=info.compress_type)
    os.replace(out, apk)


if __name__ == '__main__':
    if os.environ.get('P3_RADIO', '1') == '0':
        print('radio patch disabled'); sys.exit(0)
    patch_apk(sys.argv[1])

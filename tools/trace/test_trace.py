#!/usr/bin/env python3
"""Unicorn test of the draw trace on the real patched lib (built with P3_TRACE=1): usage [P3_VCODE=25] test_trace.py <patched split_config.arm64_v8a.apk>
Calls each hooked draw function: nothing is logged until the pause screen is recognised (text "Resume"); then every call site is logged once (kind, caller address, text / id, x, y, hits++),
the top bar (y < 16 %) and menu-column texts (x > 75 %) are skipped, calls from the patch cave are ignored, and every call arrives at function + 4 with every argument register
(x0..x7, d0..d3) unchanged and the displaced first instruction done."""
import io, json, os, struct, sys, zipfile
from unicorn import *
from unicorn.arm64_const import *
from elftools.elf.elffile import ELFFile
H = os.path.dirname(os.path.abspath(__file__)); R = os.path.join(H, '..', '..')
V306 = os.environ.get('P3_VCODE', '') == '25'
S = {int(k, 16): int(v, 16) for k, v in json.load(open(os.path.join(R, 'tools', 'port', 'sites306.json'))).items()} if V306 else {}
M = {int(k, 16): int(v[0], 16) for k, v in json.load(open(os.path.join(R, 'tools', 'port', 'map306.json'))).items()} if V306 else {}
A = lambda x: S.get(x, M.get(x, x)) if V306 else x
lib = zipfile.ZipFile(sys.argv[1]).read('lib/arm64-v8a/libpayback3.so'); e = ELFFile(io.BytesIO(lib))
mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM); BASE = 0x10000000; mu.mem_map(BASE, 0x6000000)
for s in e.iter_segments():
    if s['p_type'] == 'PT_LOAD': mu.mem_write(BASE + s['p_vaddr'], lib[s['p_offset']:s['p_offset'] + s['p_filesz']])
STK = 0x20000000; mu.mem_map(STK, 0x10000); HEAP = 0x30000000; mu.mem_map(HEAP, 0x10000)
W, Hh = 2000.0, 1000.0
RW, RH, TRC = A(0x2ac5db8), A(0x2ac5dbc), A(0x537e700)
mu.mem_write(BASE + RW, struct.pack('<f', W)); mu.mem_write(BASE + RH, struct.pack('<f', Hh))
FUNCS = [(0, A(0x22f308), 0xa0), (1, A(0x24f004), 0x70), (2, A(0x24b4a4), 0x60), (3, A(0x24f8b8), 0x50), (4, A(0x24f704), 0x70), (5, A(0x251a98), 0x80), (6, A(0x24c7cc), 0x130)]
mu.mem_write(HEAP + 0x100, b'Knife\0'); mu.mem_write(HEAP + 0x120, b'Resume\0')
def run(kind, fn, frame, lr_off, x, y, sp=0x100):
    mu.reg_write(UC_ARM64_REG_SP, STK + 0x8000); sp0 = STK + 0x8000
    args = [0x1d7, HEAP + sp, 7, 8, 9, 10, 11, 12]
    for i, a in enumerate(args): mu.reg_write(UC_ARM64_REG_X0 + i, a)
    for i, v in enumerate((x, y, 3.0, 4.0)): mu.reg_write(UC_ARM64_REG_Q0 + i, int.from_bytes(struct.pack('<d', v) if False else struct.pack('<f', v) + b'\0' * 12, 'little'))
    mu.reg_write(UC_ARM64_REG_X30, BASE + lr_off)
    done = {}
    def at_plus4(uc, a, sz, ud):
        done['x'] = [uc.reg_read(UC_ARM64_REG_X0 + i) for i in range(8)]; done['sp'] = uc.reg_read(UC_ARM64_REG_SP)
        done['s'] = [struct.unpack('<f', uc.reg_read(UC_ARM64_REG_Q0 + i).to_bytes(16, 'little')[:4])[0] for i in range(4)]; uc.emu_stop()
    h = mu.hook_add(UC_HOOK_CODE, at_plus4, begin=BASE + fn + 4, end=BASE + fn + 4)
    mu.emu_start(BASE + fn, 0, count=2000); mu.hook_del(h)
    assert done, 'did not reach function + 4'
    assert done['x'] == args and done['s'] == [x, y, 3.0, 4.0], done          # arguments untouched
    assert done['sp'] == sp0 - frame, (hex(done['sp']), hex(sp0 - frame))      # displaced instruction (pre-index stp / str) ran
def table():
    n, tot, paused = struct.unpack('<III', bytes(mu.mem_read(BASE + TRC, 12))); ents = []
    for i in range(n):
        off, hits, kind, pad, x, y, x2, y2, st = struct.unpack('<IHBBhhhh12s', bytes(mu.mem_read(BASE + TRC + 16 + 28 * i, 28))); ents.append((kind, hits, off, x, y, st.split(b'\0')[0]))
    return n, tot, paused, ents
LR = 0x2e0000
for k, fn, frame in FUNCS: run(k, fn, frame, LR + 4 * k, 1000.0, 400.0)
n, tot, paused, ents = table(); assert (n, tot, paused) == (0, 0, 0), (n, tot, paused)                           # before the pause screen: nothing logged
run(0, FUNCS[0][1], FUNCS[0][2], LR + 0x300, 1900.0, 400.0, 0x120)                                                 # "Resume" (menu column: not logged itself) starts the table
n, tot, paused, ents = table(); assert (n, tot, paused) == (0, 0, 1), (n, tot, paused)
for k, fn, frame in FUNCS: run(k, fn, frame, LR + 4 * k, 1000.0, 400.0)
n, tot, paused, ents = table(); assert n == 7 and tot == 7, (n, tot)
assert ents[0] == (0, 1, LR, 1000, 400, b'Knife'), ents[0]
assert ents[1][0] == 1 and ents[1][5] == b'01d7' and ents[1][2] == LR + 4, ents[1]
run(0, FUNCS[0][1], FUNCS[0][2], LR, 1100.0, 410.0)
n, tot, paused, ents = table(); assert n == 7 and ents[0][1] == 2 and ents[0][3] == 1100 and ents[0][4] == 410, ents[0]      # same call site: hits++
run(0, FUNCS[0][1], FUNCS[0][2], LR + 0x100, 1900.0, 400.0); assert table()[0] == 7                                  # text in the menu column: skipped
run(1, FUNCS[1][1], FUNCS[1][2], LR + 0x104, 1900.0, 400.0); assert table()[0] == 8                                  # glyph at the same x: logged
run(0, FUNCS[0][1], FUNCS[0][2], LR + 0x200, 1000.0, 100.0); assert table()[0] == 8                                  # top bar: skipped
run(0, FUNCS[0][1], FUNCS[0][2], 0x5380100, 1000.0, 400.0); assert table()[0] == 8                                   # call from the patch cave (our own text): ignored
mu.mem_write(BASE + TRC + 8, struct.pack('<I', 0))                                                                   # trace_show() on the on-foot HUD clears `paused`
run(0, FUNCS[0][1], FUNCS[0][2], LR + 0x400, 1000.0, 400.0); assert table()[0] == 8                                  # HUD again: nothing new
run(0, FUNCS[0][1], FUNCS[0][2], LR + 0x300, 1900.0, 400.0, 0x120); n, tot, paused, ents = table(); assert (n, paused) == (0, 1), (n, paused)   # next pause: table starts empty
print('ok: draw trace (%s): 7 hooks log call sites while the pause screen is open, arguments and displaced instruction preserved' % ('3.0.6' if V306 else '3.0.5'))

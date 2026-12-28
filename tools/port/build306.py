#!/usr/bin/env python3
"""Builds the v3.0.6 copies of the native blobs (assets/<name>_306.bin/.json) from the committed v3.0.5 sources.

Every address literal (0x + 6..8 hex digits) found in tools/map306.json (3.0.5 -> 3.0.6, made by mapall.py with vamap.py: code and .data are exact matches of the
aligned libs, .bss is +0xe00, patch_menu's own bss words are BSS+off with BSS 0x537de58 -> 0x537ec58) is replaced in a temp copy of the source; the unchanged tool
build.py then compiles it. Toolchains (they reproduce the committed 3.0.5 blobs byte for byte): ziglang 0.17.x + pyelftools (helmet, helmet_shop, minimap),
gcc-aarch64-linux-gnu + binutils-aarch64-linux-gnu (camera_btn, hud, radio_ui).  helmet is built with HELMET_DIAG=0 (the yellow diagnostic lines are off) like the committed 3.0.5 blob.
usage: python3 tools/port/build306.py [tool ...]   (no names = all tools)
usage: python3 tools/port/build306.py   (from the repo root)"""
import json, os, re, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
M = {int(k, 16): int(v[0], 16) for k, v in json.load(open(os.path.join(ROOT, 'tools', 'port', 'map306.json'))).items() if v[0]}
TOOLS = [('camera_btn', 'camera_btn.S', 'camera_btn'), ('helmet', 'helmet.c', 'helmet'), ('helmet_shop', 'helmet_shop.c', 'helmet_shop'),
         ('hud', 'hud.c', 'hud_images'), ('minimap', 'minimap.c', 'minimap'), ('radio_ui', 'radio_ui.c', 'radio_ui'), ('trace', 'trace.c', 'trace'), ('layout', 'layout.c', 'layout')]
LIT = re.compile(r'0x([0-9a-fA-F]{6,8})(?![0-9a-fA-F])')


def sub(m):
    v = int(m.group(1), 16)
    return '0x%x' % M[v] if v in M else m.group(0)


# Addresses built from two halves: `movz/mov xN, #lo` followed (same register, a few characters later: newline, `\n` in inline asm, a comment) by `movk xN, #hi, lsl #16`.
# LIT cannot see those (camera_btn.S, the asm strings in minimap.c): they were left at their 3.0.5 value in the first 3.0.6 blobs (the camera hook called the middle of a
# function and the Scope / HUD words were read and written at the wrong bss address). hi:lo must be in the map when it looks like an address (< 0x6000000); other
# values (float bit patterns, sizes, flags) are left alone, and an unmapped address-like pair aborts the build.
SPLIT = re.compile(r'(?P<a>\b(?:movz|mov)\s+(?P<r>[xw](?:\d+|\\[A-Za-z_]+)),\s*#)0x(?P<lo>[0-9a-fA-F]{1,4})(?P<mid>(?:(?!movk|movz|mov\s)[^\n;]|\\n|\n|//[^\n]*){0,60}?)(?P<b>\bmovk\s+(?P=r),\s*#)0x(?P<hi>[0-9a-fA-F]{1,4})(?P<c>,\s*lsl\s*#16)')


def split_sub(m):
    v = int(m.group('hi'), 16) << 16 | int(m.group('lo'), 16)
    if v < 0x100000 or v >= 0x6000000: return m.group(0)
    if v not in M: raise SystemExit('unmapped address-like movz/movk pair 0x%x in %s' % (v, m.group(0).replace('\n', ' ')))
    n = M[v]
    return '%s0x%x%s%s0x%x%s' % (m.group('a'), n & 0xFFFF, m.group('mid'), m.group('b'), n >> 16, m.group('c'))


TOOLS = [t for t in TOOLS if not sys.argv[1:] or t[0] in sys.argv[1:]]   # optional: only build the named tools (e.g. build306.py hud)
for tool, src, out in TOOLS:
    if sys.argv[1:] and tool not in sys.argv[1:]: continue
    t = tempfile.mkdtemp()
    shutil.copytree(os.path.join(ROOT, 'assets'), os.path.join(t, 'assets'))
    shutil.copytree(os.path.join(ROOT, 'tools', tool), os.path.join(t, 'tools', tool))
    p = os.path.join(t, 'tools', tool, src)
    text = open(p).read()
    text, nsplit = SPLIT.subn(split_sub, text)      # split pairs first (their halves are shorter than LIT's 6 digits)
    open(p, 'w').write(LIT.sub(sub, text))
    env = dict(os.environ, HELMET_DIAG=os.environ.get('HELMET_DIAG', '0'))
    subprocess.check_call([sys.executable, os.path.join(t, 'tools', tool, 'build.py')], env=env, stdout=subprocess.DEVNULL)
    for ext in ('bin', 'json'):
        shutil.copy(os.path.join(t, 'assets', '%s.%s' % (out, ext)), os.path.join(ROOT, 'assets', '%s_306.%s' % (out, ext)))
    print(out, 'built for 3.0.6:', len(re.findall(LIT, text)), 'literals scanned,', nsplit, 'movz/movk pairs scanned')

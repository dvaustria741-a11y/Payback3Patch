#!/usr/bin/env python3
"""Align two libpayback3.so builds (old -> new) instruction by instruction.

Words of the first PT_LOAD (code + rodata) are masked so that PC-relative operands do not matter, then matched by unique
windows (anchors) and, between anchors, by difflib. Result: for every old word index either the new index or None (changed/removed).
Usage: align.py old.so new.so   (prints a summary; import `align()` for the map)
"""
import struct, sys, difflib
import numpy as np


def load(path):
    d = open(path, 'rb').read()
    phoff = struct.unpack_from('<Q', d, 0x20)[0]
    phnum = struct.unpack_from('<H', d, 0x38)[0]
    segs = []
    for i in range(phnum):
        t, fl, off, v, pa, fs, ms, al = struct.unpack_from('<IIQQQQQQ', d, phoff + i * 56)
        if t == 1: segs.append((off, v, fs, ms, fl))
    return d, segs


def mask_words(w):
    """w: uint32 numpy array of the code segment. Returns masked copy (PC-relative immediates and adrp-based low12 cleared)."""
    m = w.copy()
    b = (w & np.uint32(0x7C000000)) == np.uint32(0x14000000)           # B / BL
    m[b] &= np.uint32(0xFC000000)
    a = (w & np.uint32(0x1F000000)) == np.uint32(0x10000000)           # ADR / ADRP
    m[a] &= np.uint32(0x9F00001F)
    l = (w & np.uint32(0x3B000000)) == np.uint32(0x18000000)           # LDR literal
    m[l] &= np.uint32(0xFF00001F)
    bc = (w & np.uint32(0xFF000010)) == np.uint32(0x54000000)          # B.cond
    m[bc] &= np.uint32(0xFF00001F)
    cb = (w & np.uint32(0x7E000000)) == np.uint32(0x34000000)          # CBZ / CBNZ
    m[cb] &= np.uint32(0xFF00001F)
    tb = (w & np.uint32(0x7E000000)) == np.uint32(0x36000000)          # TBZ / TBNZ
    m[tb] &= np.uint32(0xFFF8001F)
    # imm12 of ADD/LDR/STR whose base register was loaded by an ADRP within the previous 6 words
    adrp = np.nonzero((w & np.uint32(0x9F000000)) == np.uint32(0x90000000))[0]
    for k in range(1, 7):
        idx = adrp + k
        idx = idx[idx < len(w)]
        rd = (w[idx - k] & np.uint32(0x1F))
        x = w[idx]
        rn = (x >> np.uint32(5)) & np.uint32(0x1F)
        is_add = (x & np.uint32(0x7F800000)) == np.uint32(0x11000000)
        is_ldst = (x & np.uint32(0x3B000000)) == np.uint32(0x39000000)
        ok = (rn == rd) & (is_add | is_ldst)
        sel = idx[ok]
        m[sel] &= np.uint32(0xFFC003FF)
    return m


def align(old_path, new_path, win=8):
    do, so = load(old_path); dn, sn = load(new_path)
    fo, vo, fso = so[0][0], so[0][1], so[0][2]
    fn, vn, fsn = sn[0][0], sn[0][1], sn[0][2]
    wo = np.frombuffer(do[fo:fo + fso], dtype='<u4').astype(np.uint32)
    wn = np.frombuffer(dn[fn:fn + fsn], dtype='<u4').astype(np.uint32)
    mo, mn = mask_words(wo), mask_words(wn)
    # unique-window anchors
    def windows(m):
        n = len(m) - win + 1
        h = np.zeros(n, dtype=np.uint64)
        for k in range(win):
            h = h * np.uint64(1000003) + m[k:k + n].astype(np.uint64)
        return h
    ho, hn = windows(mo), windows(mn)
    uo, io, co = np.unique(ho, return_index=True, return_counts=True)
    un, in_, cn = np.unique(hn, return_index=True, return_counts=True)
    so_ = {int(h): int(i) for h, i, c in zip(uo, io, co) if c == 1}
    sn_ = {int(h): int(i) for h, i, c in zip(un, in_, cn) if c == 1}
    pairs = sorted((so_[h], sn_[h]) for h in so_ if h in sn_)
    # longest increasing subsequence on the new index
    import bisect
    tails, tidx, prev = [], [], [-1] * len(pairs)
    for p, (i, j) in enumerate(pairs):
        k = bisect.bisect_left(tails, j)
        if k == len(tails): tails.append(j); tidx.append(p)
        else: tails[k] = j; tidx[k] = p
        prev[p] = tidx[k - 1] if k > 0 else -1
    chain = []
    p = tidx[-1] if tidx else -1
    while p != -1: chain.append(pairs[p]); p = prev[p]
    chain.reverse()
    # extend every anchor window and fill the gaps
    mapping = np.full(len(wo), -1, dtype=np.int64)
    exact = np.zeros(len(wo), dtype=bool)
    anchors = [(0, 0)] + chain + [(len(wo), len(wn))]
    def fill(a0, a1, b0, b1):
        # align mo[a0:a1] with mn[b0:b1]
        if a0 >= a1 or b0 >= b1: return
        if a1 - a0 == b1 - b0 and np.array_equal(mo[a0:a1], mn[b0:b1]):
            mapping[a0:a1] = np.arange(b0, b1); exact[a0:a1] = True; return
        # trim equal prefix/suffix
        while a0 < a1 and b0 < b1 and mo[a0] == mn[b0]:
            mapping[a0] = b0; exact[a0] = True; a0 += 1; b0 += 1
        while a0 < a1 and b0 < b1 and mo[a1 - 1] == mn[b1 - 1]:
            mapping[a1 - 1] = b1 - 1; exact[a1 - 1] = True; a1 -= 1; b1 -= 1
        if a0 >= a1 or b0 >= b1: return
        if (a1 - a0) * (b1 - b0) > 4_000_000:
            return                              # too big: leave unmapped
        sm = difflib.SequenceMatcher(None, mo[a0:a1].tolist(), mn[b0:b1].tolist(), autojunk=False)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == 'equal':
                for k in range(i2 - i1):
                    mapping[a0 + i1 + k] = b0 + j1 + k; exact[a0 + i1 + k] = True
    last = (0, 0)
    for (i, j) in anchors[1:]:
        # anchor window [i, i+win) matches [j, j+win); gap before it is (last_end .. i)
        fill(last[0], i, last[1], j)
        if i < len(wo):
            end = min(i + win, len(wo))
            fill(i, end, j, j + (end - i))
            last = (end, j + (end - i))
        else:
            last = (i, j)
    return dict(wo=wo, wn=wn, mo=mo, mn=mn, mapping=mapping, exact=exact, vo=vo, vn=vn, do=do, dn=dn, so=so, sn=sn)


if __name__ == '__main__':
    r = align(sys.argv[1], sys.argv[2])
    m, ex = r['mapping'], r['exact']
    n = len(m)
    print('old words', n, 'mapped', int((m >= 0).sum()), 'exact(masked-equal)', int(ex.sum()))
    # runs of unmapped old words
    um = np.nonzero(m < 0)[0]
    runs = []
    for i in um:
        if runs and i == runs[-1][1] + 1: runs[-1][1] = i
        else: runs.append([i, i])
    print('unmapped runs:', len(runs), 'words:', len(um))
    big = sorted(runs, key=lambda r_: r_[0] - r_[1])[:15]
    for a, b in big: print('  old %#x..%#x (%d words)' % (a * 4, b * 4 + 4, b - a + 1))

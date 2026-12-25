#!/usr/bin/env python3
"""Compare two P3Probe.bin files (scripts/patch_probe.py): python3 diff_probe.py NOT_RAGDOLLED.bin RAGDOLLED.bin
Prints functions that ran only in B, or at least 3x more often in B (counts are cumulative per game session)."""
import struct, sys

def load(p):
    d = open(p, 'rb').read()
    assert d[:4] == b'PRB1', 'not a P3Probe file'
    n = struct.unpack_from('<I', d, 4)[0]
    a = struct.unpack_from('<%dI' % n, d, 8)
    c = struct.unpack_from('<%dI' % n, d, 8 + 4 * n)
    return dict(zip(a, c))

A, B = load(sys.argv[1]), load(sys.argv[2])
rows = []
for f in sorted(set(A) | set(B)):
    x, y = A.get(f, 0), B.get(f, 0)
    if y > 0 and (x == 0 or y >= 3 * x): rows.append((x == 0, y, f, x))
for only, y, f, x in sorted(rows, reverse=True):
    print('0x%x  A=%d  B=%d  %s' % (f, x, y, 'ONLY IN B' if only else ''))
print(len(rows), 'functions')

#!/usr/bin/env python3
"""Builds the replacement jump clip (clip 29, 9 frames @30fps, same timing as stock) from the sprint cycle's poses:
stand -> gather -> push off -> leap (front knee up, trail leg back) -> reach -> land -> stand.
Usage: make_jump.py <male.dat(lzma)> <out.bin> [preview.png]"""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, animlib as L
SRC = 6                                   # sprint clip supplies the poses
KEYS = [('s', 29, 0), ('c', SRC, 4), ('c', SRC, 2), ('c', SRC, 12), ('c', SRC, 10), ('c', SRC, 11), ('c', SRC, 14), ('c', SRC, 6), ('s', 29, 8)]
def slerp(a, b, t):
    d = (a * b).sum(-1, keepdims=True); b = np.where(d < 0, -b, b); d = np.abs(d).clip(0, 1)
    th = np.arccos(d); s = np.sin(th); w1 = np.where(s < 1e-6, 1 - t, np.sin((1 - t) * th) / np.where(s < 1e-6, 1, s))
    w2 = np.where(s < 1e-6, t, np.sin(t * th) / np.where(s < 1e-6, 1, s)); q = w1 * a + w2 * b
    return q / np.linalg.norm(q, axis=-1, keepdims=True)
def build(A):
    cache = {}
    def get(i):
        if i not in cache: cache[i] = A.clip(i)
        return cache[i]
    P, Q = [], []
    for _, ci, fi in KEYS:
        p, q, _ = get(ci); P.append(p[fi]); Q.append(q[fi])
    P, Q = np.array(P), np.array(Q)
    # light smoothing of the key poses (3-tap) so the transitions between sprint phases are not abrupt
    P2, Q2 = P.copy(), Q.copy()
    for t in range(1, len(P) - 1):
        P2[t] = .25 * P[t - 1] + .5 * P[t] + .25 * P[t + 1]
        Q2[t] = slerp(slerp(Q[t - 1], Q[t + 1], .5), Q[t], .5)
    return P2, Q2
if __name__ == '__main__':
    A = L.Anim(L.unpack(open(sys.argv[1], 'rb').read()))
    P, Q = build(A); open(sys.argv[2], 'wb').write(L.enc_clip(A, P, Q, 30))
    if len(sys.argv) > 3:
        from render import sheet
        sheet(A, [(L.fk2(A.parent, P[t], Q[t]), 'f%d' % t) for t in range(len(P))], sys.argv[3], views=('side', 'front'), ncol=9, title='new jump')

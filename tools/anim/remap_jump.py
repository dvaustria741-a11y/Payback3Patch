#!/usr/bin/env python3
"""Re-times assets/jump_run.bin to the part of the clip the game actually plays in the air.
The game scrubs clip 29-style jumps by jump phase: airborne it runs from frame 4 (0.5) to frame 8 (1.0) and holds frame 8 until touchdown.
So frames 4..8 must be the whole leap (glide -> tuck -> reach -> descent) and frames 0..3 the push-off. Works on the existing poses
(no ped.ifp needed). Usage: remap_jump.py <male.dat(lzma)> <in.bin> <out.bin> [preview.png]"""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, animlib as L, gta_retarget as G
def load(A, path):
    d = open(path, 'rb').read(); A.d = A.d + d; A.clips = A.clips + [(len(A.d) - len(d), 9, 30)]
    p, q, _ = A.clip(len(A.clips) - 1); return p, q
def remap(P, Q):
    mid_p = (P[2] + P[3]) / 2; mid_q = np.array([G.slerp(Q[2, b], Q[3, b], 0.5) for b in range(33)])
    order = [P[0], P[1], P[2], mid_p, P[3], P[4], P[5], P[6], P[7]]
    qord = [Q[0], Q[1], Q[2], mid_q, Q[3], Q[4], Q[5], Q[6], Q[7]]
    return np.array(order), np.array(qord)
if __name__ == '__main__':
    A = L.Anim(L.unpack(open(sys.argv[1], 'rb').read())); P, Q = load(A, sys.argv[2]); P, Q = remap(P, Q)
    data = L.enc_clip(A, P, Q, 30); assert len(data) == 4 + 396 * 9; open(sys.argv[3], 'wb').write(data)
    if len(sys.argv) > 4:
        from render import sheet
        sheet(A, [(L.fk2(A.parent, P[t], Q[t]), 'f%d' % t) for t in range(9)], sys.argv[4], views=('side', 'front'), ncol=9, title='run jump (frames 4-8 airborne)')

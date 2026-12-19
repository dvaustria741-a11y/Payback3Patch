#!/usr/bin/env python3
"""Builds the walking/running jump clip (9 frames @30fps, same timing as the stock jump clip 29) from the GTA V (Franklin) ped.ifp
JUMP_launch_R / JUMP_glide poses, retargeted onto the Payback 3 skeleton (see gta_retarget.py).
Usage: make_gta_jump.py <male.dat(lzma)> <ped.ifp> <out.bin> [preview.png]"""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, animlib as L, gta_retarget as G
# last frame = GTA JUMP_land at tick 2 (pelvis -7cm, planted foot; the tick-12 crouch dropped 21cm in one frame and read as a teleport): the patch shows it on touchdown. moving jump phase = ticks since takeoff / 128 (scripts/patch_jump.py): frame i is game tick 16*i = GTA tick 8*i, i.e. GTA V JUMP_launch_R (20 ticks) then JUMP_glide at tick-20
KEYS = [('launch', 0), ('launch', 8), ('launch', 16), ('glide', 4), ('glide', 12), ('glide', 20), ('glide', 28), ('glide', 36), ('land', 2)]
NAME = {'launch': 'JUMP_launch_R', 'glide': 'JUMP_glide', 'land': 'JUMP_land'}
def build(A, an, ease=0.0):
    st = G.gta_world(an['IDLE_stance'], 0, False); sg = G.game_stand(A)
    sp, sq, _ = A.clip(29); P, Q = [], []
    for k, t in KEYS:
        if k == 's': P.append(sp[t].copy()); Q.append(sq[t].copy())
        else:
            p, q = G.retarget_pose(A, an, NAME[k], t, sg, st, conj=False); P.append(p); Q.append(q)
    P, Q = np.array(P), np.array(Q)
    P[0] = P[0] * (1 - ease) + P[1] * ease
    for b in range(33):
        Q[0, b] = G.slerp(Q[0, b], Q[1, b], ease)
    return P, Q
if __name__ == '__main__':
    A = L.Anim(L.unpack(open(sys.argv[1], 'rb').read())); an = G.parse(sys.argv[2])
    P, Q = build(A, an); data = L.enc_clip(A, P, Q, 30); open(sys.argv[3], 'wb').write(data)
    assert len(data) == 4 + 396 * 9
    if len(sys.argv) > 4:
        from render import sheet
        sheet(A, [(L.fk2(A.parent, P[t], Q[t]), 'f%d' % t) for t in range(9)], sys.argv[4], views=('side', 'front'), ncol=9, title='GTA V run jump')

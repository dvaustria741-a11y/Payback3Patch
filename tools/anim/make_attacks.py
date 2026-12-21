#!/usr/bin/env python3
"""Builds assets/knife.bin: clip 50 = 4 knife attacks of 30 frames each (slash, backhand, stab, overhead).
scripts/patch_knife.py plays one segment per attack.
Segment 0 is the pack slash (assets/knife_slash.bin, from make_knife.py); 1-3 are posed here on the stock rest skeleton.
Usage: make_attacks.py <stock male.dat> assets/knife_slash.bin assets/knife.bin [preview.png]
"""
import os, struct, sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, animlib as L, gta_retarget as G

SEG, FPS = 30, 30
# (right, forward, up) directions: upper arm, forearm, blade | left upper arm, left forearm
GUARD = ((.2, .15, -1), (0, .8, -.5), (0, 1, .2), (-.25, .15, -1), (.1, .8, .1))
MOVES = {
    'backhand': (((-.2, .6, -.5), (-.8, .5, .4), (-.7, .3, .6)), ((.7, .55, -.2), (.7, .7, .05), (.85, .5, 0))),
    'stab':     (((.25, -.6, -.75), (0, 1, .1), (0, 1, 0)),      ((0, .95, -.15), (-.1, 1, .05), (0, 1, 0))),
    'overhead': (((.35, .15, .9), (-.1, -.45, .9), (0, .1, 1)),  ((.15, .85, -.25), (-.1, .7, -.7), (0, .9, -.45))),
}

def vec(v):                       # game axes: right = -x, forward = -y, up = +z
    a = np.array([-v[0], -v[1], v[2]], float); return a / np.linalg.norm(a)

def align(a, b):
    a = a / np.linalg.norm(a); b = b / np.linalg.norm(b)
    v = np.cross(a, b); c = float(a @ b); s2 = float(v @ v)
    if s2 < 1e-12: return np.eye(3)
    k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + k + k @ k * ((1 - c) / s2)

def resample(Q, n):
    out = []
    for i in range(n):
        x = i * (len(Q) - 1) / (n - 1); a = int(x); b = min(a + 1, len(Q) - 1)
        out.append(np.array([G.slerp(Q[a][k], Q[b][k], x - a) for k in range(33)]))
    return out

def main(male, slash, out, preview=None):
    A = L.Anim(L.unpack(open(male, 'rb').read()))
    raw = open(slash, 'rb').read()
    n, slot, size = struct.unpack('<BBI', raw[:6]); assert (n, slot, size) == (1, 50, len(raw) - 6)
    nf = struct.unpack('<H', raw[6:8])[0]; d = raw[10:]
    pos = np.zeros((nf, 33, 3)); Q = np.zeros((nf, 33, 4)); p = 0
    for b in range(33):
        for k in range(3):
            acc = 0
            for t in range(nf):
                acc = (acc + struct.unpack_from('<H', d, p)[0]) & 0xffff; p += 2
                pos[t, b, k] = (acc - 65536 if acc >= 32768 else acc) / A.scale
    pos += A.bind_off[None]; x = y = z = 0
    for b in range(33):
        for t in range(nf):
            a, bb, c = struct.unpack_from('<3H', d, p); p += 6; x ^= a; y ^= bb; z ^= c; Q[t, b] = L.dec_quat(x, y, z)
    rpos, rq = A.clip(44)[:2]; rest = rq[-1].copy()
    rest[24:25] = Q[0][24:25]                                   # grip bone as before
    for b in (1, 2, 8, 9, 16, 17, 18, 19, 24, 25, 26): rest[b] = Q[0][b]
    Rr = G.game_world_R(A, rest); J = L.fk2(A.parent, pos[0], rest)

    def pose(ru, rf, blade, lu, lf):
        Rn = {5: Rr[5], 6: Rr[6], 7: Rr[7]}
        q1 = align(J[13] - J[12], vec(ru)); q2 = align(q1 @ (J[15] - J[13]), vec(rf))
        Rn[12] = q1 @ Rr[12]; Rn[13] = q2 @ q1 @ Rr[13]; h = q2 @ q1 @ Rr[15]
        Rn[15] = align(h[:, 2], vec(blade)) @ h                 # blade = hand-local +z
        l1 = align(J[21] - J[20], vec(lu)); l2 = align(l1 @ (J[23] - J[21]), vec(lf))
        Rn[20] = l1 @ Rr[20]; Rn[21] = l2 @ l1 @ Rr[21]; Rn[23] = l2 @ l1 @ Rr[23]
        q = rest.copy()
        for b in (12, 13, 15, 20, 21, 23): q[b] = G.mat2q((Rn[A.parent[b]].T @ Rn[b]).T)
        q[14] = q[13]; q[22] = q[21]
        return q

    guard = pose(*GUARD)
    seq = resample(list(Q), SEG)
    for name, (wind, hit) in MOVES.items():
        w = pose(*wind, *GUARD[3:]); h = pose(*hit, *GUARD[3:])
        keys = [(0, guard), (8, w), (14, h), (19, h), (SEG - 1, guard)]
        for f in range(SEG):
            for (a, qa), (b, qb) in zip(keys, keys[1:]):
                if a <= f <= b:
                    u = (f - a) / (b - a); u = u * u * (3 - 2 * u)
                    seq.append(np.array([G.slerp(qa[k], qb[k], u) for k in range(33)])); break
    Qa = np.array(seq); P = np.repeat(pos[0][None], len(Qa), axis=0)
    data = L.enc_clip(A, P, Qa, FPS)
    open(out, 'wb').write(struct.pack('<BBI', 1, 50, len(data)) + data)
    print('knife.bin: %d frames' % len(Qa))
    if preview:
        import knifeview as V
        fr = []
        for s, nm in enumerate(['slash'] + list(MOVES)):
            for f in (8, 14):
                t = s * SEG + f; j = L.fk2(A.parent, P[t], Qa[t]); j[24] = j[15] + 35 * G.game_world_R(A, Qa[t])[15][:, 2]
                fr.append((j, '%s f%d' % (nm, f)))
        V.sheet(A, fr, preview, views=('cam', 'side', 'top'), title='knife attacks')

if __name__ == '__main__':
    main(*sys.argv[1:])

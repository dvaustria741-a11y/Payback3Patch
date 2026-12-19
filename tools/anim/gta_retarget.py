#!/usr/bin/env python3
"""Retargets GTA San Andreas / GTA V style ANP3 ped.ifp clips onto the Payback 3 character skeleton (33 bones).
World-space delta retarget: for every mapped bone, delta = R_anim_world * R_stand_world^-1 on the GTA skeleton, applied on top of the
Payback stand pose. Needs only rotations (no GTA bind offsets). Root/pelvis height change is scaled to the Payback hip height."""
import sys, os, struct; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, animlib as L
GP = {0: -1, 1: 0, 2: 1, 3: 2, 4: 3, 5: 4, 21: 3, 22: 21, 23: 22, 24: 23, 31: 3, 32: 31, 33: 32, 34: 33, 41: 1, 42: 41, 43: 42, 51: 1, 52: 51, 53: 52}
# game bone -> GTA bone id (R = +x side)
MAP = {2: 1, 3: 2, 4: 3, 5: 3, 10: 5, 6: 21, 20: 22, 21: 23, 23: 24, 7: 31, 12: 32, 13: 33, 15: 34,
       8: 51, 17: 52, 19: 53, 9: 41, 16: 42, 18: 43}
def parse(path):
    d = open(path, 'rb').read(); assert d[:4] == b'ANP3'
    n, = struct.unpack('<I', d[32:36]); p = 36; anims = {}
    for _ in range(n):
        an = d[p:p + 24].split(b'\0')[0].decode(); nb, dsz, _u = struct.unpack('<III', d[p + 24:p + 36]); p += 36; bones = {}
        for _ in range(nb):
            ft, nf, bid = struct.unpack('<III', d[p + 24:p + 36]); p += 36; fr = []
            for _ in range(nf):
                if ft == 4:
                    qx, qy, qz, qw, t, tx, ty, tz = struct.unpack('<4hH3h', d[p:p + 16]); p += 16
                    fr.append((t, np.array([qw, qx, qy, qz]) / 4096., np.array([tx, ty, tz]) / 1024.))
                else:
                    qx, qy, qz, qw, t = struct.unpack('<4hH', d[p:p + 10]); p += 10
                    fr.append((t, np.array([qw, qx, qy, qz]) / 4096., None))
            bones[bid] = fr
        anims[an] = bones
    return anims
def slerp(a, b, t):
    a = a / np.linalg.norm(a); b = b / np.linalg.norm(b); d = float(a @ b)
    if d < 0: b = -b; d = -d
    if d > .9995: q = a + t * (b - a); return q / np.linalg.norm(q)
    th = np.arccos(d); return (np.sin((1 - t) * th) * a + np.sin(t * th) * b) / np.sin(th)
def sample(fr, tt, k):
    """k: 1 -> quat, 2 -> translation. tt in ticks (1/60 s)."""
    ts = [f[0] for f in fr]
    if tt <= ts[0]: i = 0; u = 0.
    elif tt >= ts[-1]: i = len(fr) - 2 if len(fr) > 1 else 0; u = 1. if len(fr) > 1 else 0.
    else:
        i = max(j for j in range(len(ts)) if ts[j] <= tt); u = (tt - ts[i]) / (ts[i + 1] - ts[i])
    if k == 1: return slerp(fr[i][1], fr[min(i + 1, len(fr) - 1)][1], u)
    if fr[0][2] is None: return None
    return fr[i][2] * (1 - u) + fr[min(i + 1, len(fr) - 1)][2] * u
def qm(q, conj):
    w, x, y, z = q
    if conj: x, y, z = -x, -y, -z
    return L.quat_mat((w, x, y, z))
ORDER = 0
def gta_world(bones, tt, conj):
    Rw = {}
    for b in sorted(GP):
        R = qm(sample(bones[b], tt, 1), conj); p = GP[b]
        Rw[b] = R if p < 0 else (Rw[p] @ R if ORDER == 0 else R @ Rw[p])
    return Rw
def mat2q(M):
    t = np.trace(M)
    if t > 0: s = np.sqrt(t + 1) * 2; q = [s / 4, (M[2, 1] - M[1, 2]) / s, (M[0, 2] - M[2, 0]) / s, (M[1, 0] - M[0, 1]) / s]
    else:
        i = int(np.argmax(np.diag(M))); j, k = (i + 1) % 3, (i + 2) % 3
        s = np.sqrt(1 + M[i, i] - M[j, j] - M[k, k]) * 2; q = [0] * 4; q[0] = (M[k, j] - M[j, k]) / s
        q[1 + i] = s / 4; q[1 + j] = (M[j, i] + M[i, j]) / s; q[1 + k] = (M[k, i] + M[i, k]) / s
    q = np.array(q); return q / np.linalg.norm(q)
def game_stand(A, ci=1, fi=0):
    pos, q, _ = A.clip(ci); return pos[fi].copy(), q[fi].copy()
def game_world_R(A, q):
    Rw = [None] * 33
    for b in range(33):
        R = L.quat_mat(q[b]).T; p = A.parent[b]; Rw[b] = R if p < 0 else Rw[p] @ R
    return Rw
FLIP_FWD = np.diag([1, -1, 1])   # GTA peds face +y, the Payback skeleton faces -y: reflect the forward axis (x/left-right stays)
def retarget_pose(A, ganims, name, tt, stand_g, stand_gta, conj=False, mirror=False, root_scale=1.0, flip_fwd=True):
    spos, sq = stand_g; Rs = game_world_R(A, sq)
    bones = ganims[name]; Rg = gta_world(bones, tt, conj); Rs_g = stand_gta
    pos = spos.copy(); q = sq.copy(); Rw = [None] * 33; Rn = {}
    for b in range(33):
        p = A.parent[b]
        if b in MAP:
            g = MAP[b]; D = Rg[g] @ Rs_g[g].T
            if flip_fwd: D = FLIP_FWD @ D @ FLIP_FWD
            if mirror: M = np.diag([-1, 1, 1]); D = M @ D @ M
            Rn[b] = D @ Rs[b]
        else:
            Rn[b] = (Rn[p] @ (Rs[p].T @ Rs[b])) if p >= 0 else Rs[b]
        loc = Rn[b] if p < 0 else Rn[p].T @ Rn[b]
        q[b] = mat2q(loc.T)
    q[14] = q[13]; q[22] = q[21]   # bones 14/22 are twin upper-arm bones (stock clips give them the same rotation as 13/21); left at the standing rotation they stretch/bend the arm skin
    tr = sample(bones[0], tt, 2); tr0 = sample(ganims['IDLE_stance'][0], 0, 2)
    if tr is not None and tr0 is not None:
        d = (tr - tr0) * 100 * root_scale; pos[1] = spos[1] + np.array([0, 0, d[2]]) * 0 + np.array([0, 0, d[2]])
    return pos, q

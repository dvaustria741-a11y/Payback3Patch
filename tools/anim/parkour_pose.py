#!/usr/bin/env python3
"""Pose authoring for the parkour clip (written from scratch, no GTA data). A pose is a dict of limb segment angles; `solve` turns it into the 33 bone
rotations of the Payback 3 skeleton by aiming every controlled bone at a world direction (minimal swing from the idle pose), feet and hands inherit.
World axes of the skeleton: +z up, forward = -y, +x = the 'A' side (bones 8/17/20/21), -x = the 'B' side (9/16/12/13).
Angles: pitch = swing from hanging straight down towards forward (90 = horizontal forward, 180 = straight up, negative = backwards), out = swing away from the body."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, animlib as L

CHILD = {2: 3, 3: 4, 4: 5, 5: 10, 10: 11, 20: 21, 21: 23, 12: 13, 13: 15, 8: 17, 17: 19, 9: 16, 16: 18}
SIDE = {'A': dict(arm=(20, 21), leg=(8, 17), sx=1.0), 'B': dict(arm=(12, 13), leg=(9, 16), sx=-1.0)}
FEET = (18, 19, 25, 26)
HANDS = {'A': 23, 'B': 15}


def d3(pitch, out, sx):
    """direction (world) for a limb segment, pitch/out in degrees"""
    p, o = np.radians(pitch), np.radians(out)
    return np.array([sx * np.sin(o), -np.sin(p) * np.cos(o), -np.cos(p) * np.cos(o)])


def mat2q(M):
    t = np.trace(M)
    if t > 0:
        s = np.sqrt(t + 1) * 2; q = [s / 4, (M[2, 1] - M[1, 2]) / s, (M[0, 2] - M[2, 0]) / s, (M[1, 0] - M[0, 1]) / s]
    else:
        i = int(np.argmax(np.diag(M))); j, k = (i + 1) % 3, (i + 2) % 3
        s = np.sqrt(1 + M[i, i] - M[j, j] - M[k, k]) * 2; q = [0.0] * 4; q[0] = (M[k, j] - M[j, k]) / s
        q[1 + i] = s / 4; q[1 + j] = (M[j, i] + M[i, j]) / s; q[1 + k] = (M[k, i] + M[i, k]) / s
    q = np.array(q); return q / np.linalg.norm(q)


def swing(a, b):
    a = a / np.linalg.norm(a); b = b / np.linalg.norm(b); v = np.cross(a, b); c = float(a @ b)
    if c < -0.9999:
        ax = np.cross(a, [1, 0, 0]); ax = ax / np.linalg.norm(ax) if np.linalg.norm(ax) > 1e-6 else np.array([0, 1, 0.]); return 2 * np.outer(ax, ax) - np.eye(3)
    K = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]]); return np.eye(3) + K + K @ K / (1 + c)


class Rig:
    def __init__(self, A, clip=1, frame=0):
        self.A = A; p, q, _ = A.clip(clip); self.bp = p[frame].copy(); self.bq = q[frame].copy()
        self.Rl = [L.quat_mat(self.bq[b]).T for b in range(33)]
        self.Rwb = [None] * 33; self.Pwb = np.zeros((33, 3))
        for b in range(33):
            pr = A.parent[b]
            if pr < 0: self.Rwb[b] = self.Rl[b]; self.Pwb[b] = self.bp[b]
            else: self.Rwb[b] = self.Rwb[pr] @ self.Rl[b]; self.Pwb[b] = self.Pwb[pr] + self.Rwb[pr] @ self.bp[b]

    def solve(self, pose, ground=True):
        """pose keys: lean (deg forward), bend (deg sideways, + towards A), head (extra head pitch), A_arm/B_arm = (upper_pitch, upper_out, fore_pitch, fore_out),
        A_leg/B_leg = (thigh_pitch, thigh_out, shin_pitch, shin_out). Returns pos[33,3], quat[33,4], world joints[33,3]."""
        A = self.A; par = A.parent; T = {}
        lean = pose.get('lean', 0.0); bend = pose.get('bend', 0.0); head = pose.get('head', 0.0)
        for b, w in ((2, .25), (3, .6), (4, 1.0)):
            a = np.radians(lean * w); s = np.radians(bend * w); T[b] = np.array([0, -np.sin(a), np.cos(a)]) + np.array([np.sin(s), 0, 0])
        a = np.radians(lean * .75 + head); T[5] = np.array([0, -np.sin(a), np.cos(a)])
        a = np.radians(lean * .5 + head); T[10] = np.array([0, -np.sin(a), np.cos(a)])
        for k, sd in SIDE.items():
            up, fo = sd['arm']; ap = pose.get(k + '_arm', (0, 10, 0, 5)); T[up] = d3(ap[0], ap[1], sd['sx']); T[fo] = d3(ap[2], ap[3], sd['sx'])
            th, sh = sd['leg']; lp = pose.get(k + '_leg', (0, 3, 0, 0)); T[th] = d3(lp[0], lp[1], sd['sx']); T[sh] = d3(lp[2], lp[3], sd['sx'])
        Rw = [None] * 33
        for b in range(33):
            pr = par[b]
            if b in T:
                d0 = self.Pwb[CHILD[b]] - self.Pwb[b]; Rw[b] = swing(d0, T[b]) @ self.Rwb[b]
            else:
                Rw[b] = self.Rl[b] if pr < 0 else Rw[pr] @ self.Rl[b]
        q = np.zeros((33, 4)); pos = self.bp.copy()
        for b in range(33):
            pr = par[b]; Rn = Rw[b] if pr < 0 else Rw[pr].T @ Rw[b]; q[b] = mat2q(Rn.T)
        P = L.fk2(par, pos, q)
        if ground:
            pos[0][2] -= min(P[i][2] for i in FEET) - 1.5; P = L.fk2(par, pos, q)
        return pos, q, P


def lerp_pose(a, b, u):
    out = {}
    for k in set(a) | set(b):
        x = a.get(k, b.get(k)); y = b.get(k, a.get(k)); out[k] = tuple(np.array(x, float) * (1 - u) + np.array(y, float) * u) if isinstance(x, tuple) else x * (1 - u) + y * u
    return out


def ease(u): return u * u * (3 - 2 * u)

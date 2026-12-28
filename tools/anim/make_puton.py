#!/usr/bin/env python3
"""Builds assets/helmet_anim.bin (slot 35 of the male anim file): frames 0..8 = the unchanged moving-jump clip (assets/jump_run.bin), then for every bike seat clip
in BASES a block of NF frames in which the rider lifts both hands from the grips to the sides of the head and back down (put the helmet on; played backwards = take it off).
Each block starts from the stock seat clip (27 = police / cruiser bike, 28 = crouched bike) frame 0 and only re-aims the arm bones (upper arm + forearm of both sides),
so the rest of the pose (legs, spine, head) is exactly the stock seat pose and the override does not jump. Written from scratch; arm targets come from a two-bone IK.
usage: make_puton.py <male.dat(lzma)> <jump_run.bin> <out.bin> [preview.png]   (also writes <out>.json = {"nf":..,"bases":{clip:first frame}})"""
import copy, json, os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, animlib as L

BASES = (27, 28)      # seat clips (ti+0x4a2 of the vehicle's type info = the driver's clip, see tools/helmet/helmet.c)
NF = 24               # frames per block
UP_A, FO_A, HA_A = 20, 21, 23
UP_B, FO_B, HA_B = 12, 13, 15
HEAD = 10
CHILD = {UP_A: FO_A, FO_A: HA_A, UP_B: FO_B, FO_B: HA_B}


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


def unit(v): return v / np.linalg.norm(v)
def ease(u): return u * u * (3 - 2 * u)


def two_bone(sh, target, l1, l2, pole):
    """elbow position for a shoulder at `sh`, a hand that should reach `target`, bone lengths l1 (upper) / l2 (fore); `pole` = direction the elbow bends towards"""
    d = target - sh; dist = np.linalg.norm(d); dist = min(max(dist, abs(l1 - l2) + 1e-3), l1 + l2 - 1e-3); axis = unit(d)
    a = (l1 * l1 - l2 * l2 + dist * dist) / (2 * dist); h = np.sqrt(max(l1 * l1 - a * a, 0))
    pp = pole - axis * (pole @ axis); pp = unit(pp)
    return sh + axis * a + pp * h


class Base:
    """world frame of one stock seat-clip frame"""
    def __init__(self, A, clip, frame=0):
        self.A = A; p, q, _ = A.clip(clip); self.bp = p[frame].copy(); self.bq = q[frame].copy()
        par = A.parent
        self.Rl = [L.quat_mat(self.bq[b]).T for b in range(33)]
        self.Rwb = [None] * 33; self.Pwb = np.zeros((33, 3))
        for b in range(33):
            pr = par[b]
            if pr < 0: self.Rwb[b] = self.Rl[b]; self.Pwb[b] = self.bp[b]
            else: self.Rwb[b] = self.Rwb[pr] @ self.Rl[b]; self.Pwb[b] = self.Pwb[pr] + self.Rwb[pr] @ self.bp[b]
        side = unit(self.Pwb[UP_A] - self.Pwb[UP_B]); up = np.array([0, 0, 1.0])
        self.side = side                                                     # points to the 'A' arm
        self.fwd = unit(np.cross(side, up))                                  # horizontal, the way the rider looks
        self.up = up
        self.l = {b: np.linalg.norm(self.Pwb[CHILD[b]] - self.Pwb[b]) for b in CHILD}

    def dir0(self, b): return unit(self.Pwb[CHILD[b]] - self.Pwb[b])

    def targets(self, hand_pos, k):
        """world directions (upper, fore) of both arms for hands at hand_pos[k] ('A'/'B'); elbows bend outward and slightly forward"""
        out = {}
        for key, (up, fo, sx) in (('A', (UP_A, FO_A, 1.0)), ('B', (UP_B, FO_B, -1.0))):
            sh = self.Pwb[up]; hp = hand_pos[key]
            pole = self.side * sx * 0.9 + self.fwd * 0.25 + self.up * 0.1
            el = two_bone(sh, hp, self.l[up], self.l[fo], pole)
            out[up] = unit(el - sh); out[fo] = unit(hp - el)
        return out

    def solve(self, T):
        """quats for aiming the given bones at world directions T[b]; everything else keeps its stock local rotation (hands inherit)"""
        par = self.A.parent; Rw = [None] * 33
        for b in range(33):
            pr = par[b]
            if b in T: Rw[b] = swing(self.dir0(b), T[b]) @ self.Rwb[b]
            else: Rw[b] = self.Rl[b] if pr < 0 else Rw[pr] @ self.Rl[b]
        q = np.zeros((33, 4))
        for b in range(33):
            pr = par[b]; Rn = Rw[b] if pr < 0 else Rw[pr].T @ Rw[b]; q[b] = mat2q(Rn.T)
        return q


def block(A, clip):
    B = Base(A, clip)
    head = B.Pwb[HEAD]
    T0 = {b: B.dir0(b) for b in CHILD if b in (UP_A, FO_A, UP_B, FO_B)}
    # K1: hands up in front of the face, K2: hands at the sides of the head (a little forward), as if holding a helmet over it
    k1 = {'A': head + B.side * 15 + B.fwd * 20 + B.up * -6, 'B': head - B.side * 15 + B.fwd * 20 + B.up * -6}
    k2 = {'A': head + B.side * 8.5 + B.fwd * 3 + B.up * 0, 'B': head - B.side * 8.5 + B.fwd * 3 + B.up * 0}
    T1 = B.targets(k1, 1); T2 = B.targets(k2, 2)
    keys = [(0, T0), (6, T1), (6, T2), (5, T2), (6, T0)]       # (frames to reach this key from the previous one, directions); 24 frames in total
    assert sum(n for n, _ in keys) == NF - 1
    frames = []; cur = keys[0][1]; frames.append(cur)
    for n, T in keys[1:]:
        for i in range(1, n + 1):
            u = ease(i / n); frames.append({b: unit((1 - u) * cur[b] + u * T[b]) for b in T})
        cur = T
    Pq = []; Qq = []; W = []
    for T in frames:
        q = B.solve(T); Pq.append(B.bp.copy()); Qq.append(q); W.append(L.fk2(A.parent, B.bp, q))
    return np.array(Pq), np.array(Qq), W, B


def decode(A, blob):
    f, r = struct.unpack('<HH', blob[:4]); B = copy.copy(A); B.d = blob; B.clips = [(0, f, r)]
    p, q, _ = B.clip(0); return p, q


def build(A, run_blob):
    rp, rq = decode(A, run_blob); assert rp.shape[0] == 9
    Pp = [rp[i] for i in range(9)]; Qq = [rq[i] for i in range(9)]; bases = {}; allW = {}
    for c in BASES:
        p, q, W, B = block(A, c); bases[c] = len(Pp); allW[c] = (W, B)
        for i in range(NF): Pp.append(p[i]); Qq.append(q[i])
    return np.array(Pp), np.array(Qq), bases, allW


if __name__ == '__main__':
    male, run, out = sys.argv[1:4]
    A = L.Anim(L.unpack(open(male, 'rb').read()))
    Pp, Qq, bases, allW = build(A, open(run, 'rb').read())
    data = L.enc_clip(A, Pp, Qq, 30); open(out, 'wb').write(data); assert len(data) == 4 + 396 * len(Pp)
    json.dump({'nf': NF, 'bases': bases, 'frames': len(Pp)}, open(os.path.splitext(out)[0] + '.json', 'w'), indent=1)
    for c, (W, B) in allW.items():
        hd = B.Pwb[HEAD]
        d = [min(np.linalg.norm(w[HA_A] - w[HEAD]), np.linalg.norm(w[HA_B] - w[HEAD])) for w in W]
        print('clip %d block at frame %d: hand-to-head distance min %.1f cm (frame %d), start %.1f cm' % (c, bases[c], min(d), int(np.argmin(d)), d[0]))
    print('put-on clip: %d frames (%d bytes) %s' % (len(Pp), len(data), bases))
    if len(sys.argv) > 4:
        from render import sheet
        for c, (W, B) in allW.items():
            pick = [(W[f], 'clip %d f%d' % (c, f)) for f in range(0, NF, 3)]
            sheet(A, pick, sys.argv[4].replace('.png', '_%d.png' % c), views=('side', 'front'), ncol=8, title='put-on %d' % c)
